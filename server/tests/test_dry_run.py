from __future__ import annotations

import json
import uuid
from copy import deepcopy

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.domain.dry_run import DryRunRequest
from app.domain.dsl import ApplicationDSL
from app.models import Application, NodeRun, Run, WorkflowVersion
from app.services.dry_run import SIMULATION_MARKER, simulate_dry_run
from app.services.templates import blank_dsl


def _create_app(
    client: TestClient, headers: dict[str, str], template: str = "data-quality"
) -> dict:
    project = client.get("/api/projects", headers=headers).json()[0]
    response = client.post(
        "/api/apps",
        headers=headers,
        json={
            "project_id": project["id"],
            "name": f"干跑测试 {uuid.uuid4().hex[:8]}",
            "template": template,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_dry_run_api_predicts_path_approval_failures_and_labeled_export(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    payload = {
        "data_source": "SYNTHETIC",
        "input": {
            "rows": [{"project_name": "模拟项目", "owner": "", "amount": 1_200_000}],
            "fields": ["project_name", "owner", "amount"],
        },
    }
    response = client.post(
        f"/api/apps/{application['id']}/dry-runs",
        headers=auth_headers,
        json=payload,
    )
    assert response.status_code == 200
    report = response.json()
    assert report["marker"] == SIMULATION_MARKER
    assert report["is_simulation"] is True
    assert report["external_calls_executed"] is False
    assert report["predicted_paths"][0]["node_ids"][-1] == "end"
    assert report["expected_approvals"][0]["node_id"] == "approval"
    assert report["expected_approvals"][0]["expected_role"] == "EDITOR"
    assert (
        next(item for item in report["node_predictions"] if item["node_id"] == "explain")["status"]
        == "EXTERNAL_SKIPPED"
    )
    assert all(
        item["duration_source"] in {"TYPE_BASELINE", "HISTORICAL_AVERAGE"}
        for item in report["node_predictions"]
    )

    exported = client.post(
        f"/api/apps/{application['id']}/dry-runs/export",
        headers=auth_headers,
        json=payload,
    )
    assert exported.status_code == 200
    assert exported.headers["x-yenz-simulation"] == "true"
    assert "SIMULATED-dry-run-" in exported.headers["content-disposition"]
    assert json.loads(exported.content)["marker"] == SIMULATION_MARKER


def test_historical_input_and_node_duration_average_are_used(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = _create_app(client, auth_headers)
    with SessionLocal() as db:
        application = db.get(Application, created["id"])
        assert application and application.current_version_id
        historical = Run(
            application_id=application.id,
            version_id=application.current_version_id,
            workspace_id=application.workspace_id,
            status="SUCCEEDED",
            mode="FORMAL",
            input_data={
                "rows": [{"project_name": "历史项目", "amount": 90_000}],
                "fields": ["project_name", "amount"],
            },
            requested_by=application.created_by,
        )
        db.add(historical)
        db.flush()
        db.add_all(
            [
                NodeRun(
                    run_id=historical.id,
                    node_id="report",
                    node_type="REPORT_GENERATOR",
                    node_name="生成数据质量报告",
                    status="SUCCEEDED",
                    duration_ms=100,
                ),
                NodeRun(
                    run_id=historical.id,
                    node_id="report",
                    node_type="REPORT_GENERATOR",
                    node_name="生成数据质量报告",
                    status="SUCCEEDED",
                    duration_ms=300,
                ),
            ]
        )
        db.commit()
        historical_id = historical.id

    context = client.get(
        f"/api/apps/{created['id']}/dry-runs/context",
        headers=auth_headers,
    )
    assert context.status_code == 200
    assert historical_id in {item["id"] for item in context.json()["historical_runs"]}
    response = client.post(
        f"/api/apps/{created['id']}/dry-runs",
        headers=auth_headers,
        json={
            "data_source": "HISTORICAL",
            "historical_run_id": historical_id,
        },
    )
    assert response.status_code == 200
    report = response.json()
    assert report["input_source"]["type"] == "HISTORICAL"
    assert report["input_source"]["historical_run_id"] == historical_id
    prediction = next(item for item in report["node_predictions"] if item["node_id"] == "report")
    assert prediction["estimated_duration_ms"] == 200
    assert prediction["duration_source"] == "HISTORICAL_AVERAGE"
    assert prediction["historical_sample_count"] == 2


def test_condition_paths_and_cycle_guard_are_deterministic(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = _create_app(client, auth_headers, "blank")
    branching = _branching_dsl()
    with SessionLocal() as db:
        application = db.get(Application, created["id"])
        assert application and application.current_version_id
        version = db.get(WorkflowVersion, application.current_version_id)
        assert version
        dsl = ApplicationDSL.model_validate(branching)
        high = simulate_dry_run(
            db,
            application,
            version,
            dsl,
            DryRunRequest(
                input={
                    "amount": 1_500_000,
                    "simulation_approvals": {"director": "approved"},
                }
            ),
        )
        assert high["predicted_paths"][0]["node_ids"] == [
            "start",
            "amount_gate",
            "director",
            "end",
        ]
        gate = next(item for item in high["branch_evaluations"] if item["node_id"] == "amount_gate")
        assert gate["selected_edge_ids"] == ["e-high"]
        assert any(
            item["condition"] == "amount >= 1000000" and item["matched"]
            for item in gate["evaluations"]
        )

        rejected = simulate_dry_run(
            db,
            application,
            version,
            dsl,
            DryRunRequest(
                input={
                    "amount": 1_500_000,
                    "simulation_approvals": {"director": "rejected"},
                }
            ),
        )
    assert any(item["category"] == "LOOP_LIMIT" for item in rejected["possible_failures"])


def test_dry_run_never_calls_model_http_notification_or_subworkflow(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch,
) -> None:
    created = _create_app(client, auth_headers, "blank")
    raw = blank_dsl("外部服务安全干跑")
    start, end = deepcopy(raw["workflow"]["nodes"])
    raw["workflow"]["nodes"] = [
        start,
        {
            "id": "llm",
            "type": "LLM",
            "name": "模型判断",
            "position": {"x": 250, "y": 180},
            "config": {"model": "fast"},
        },
        {
            "id": "http",
            "type": "HTTP_REQUEST",
            "name": "调用业务系统",
            "position": {"x": 500, "y": 180},
            "config": {"url": "https://example.com/api"},
        },
        {
            "id": "notify",
            "type": "NOTIFICATION",
            "name": "发送通知",
            "position": {"x": 750, "y": 180},
            "config": {"message": "完成"},
        },
        {
            "id": "subflow",
            "type": "SUBWORKFLOW",
            "name": "调用子流程",
            "position": {"x": 1000, "y": 180},
            "config": {"published_slug": "never-invoked"},
        },
        end,
    ]
    raw["workflow"]["edges"] = [
        {"id": "e1", "source": "start", "target": "llm"},
        {"id": "e2", "source": "llm", "target": "http"},
        {"id": "e3", "source": "http", "target": "notify"},
        {"id": "e4", "source": "notify", "target": "subflow"},
        {"id": "e5", "source": "subflow", "target": "end"},
    ]
    with SessionLocal() as db:
        application = db.get(Application, created["id"])
        assert application and application.current_version_id
        version = db.get(WorkflowVersion, application.current_version_id)
        assert version
        version.dsl = ApplicationDSL.model_validate(raw).model_dump(mode="json")
        db.commit()

    calls = {"model": 0, "http": 0}

    async def forbidden_model(*args, **kwargs):
        calls["model"] += 1
        raise AssertionError("干跑不应调用模型")

    async def forbidden_http(*args, **kwargs):
        calls["http"] += 1
        raise AssertionError("干跑不应调用 HTTP")

    monkeypatch.setattr("app.services.model_provider.OpenAICompatibleProvider.chat", forbidden_model)
    monkeypatch.setattr("httpx.AsyncClient.request", forbidden_http)
    response = client.post(
        f"/api/apps/{created['id']}/dry-runs",
        headers=auth_headers,
        json={"data_source": "SYNTHETIC", "input": {"question": "模拟"}},
    )
    assert response.status_code == 200
    report = response.json()
    assert report["external_calls_executed"] is False
    assert calls == {"model": 0, "http": 0}
    statuses = {item["node_id"]: item["status"] for item in report["node_predictions"]}
    assert statuses["llm"] == "EXTERNAL_SKIPPED"
    assert statuses["http"] == "EXTERNAL_SKIPPED"
    assert statuses["notify"] == "EXTERNAL_SKIPPED"
    assert statuses["subflow"] == "EXTERNAL_SKIPPED"


def test_governance_comparison_uses_same_delete_and_preserves_formal_version(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    response = client.post(
        f"/api/apps/{application['id']}/dry-runs/governance-demo",
        headers=auth_headers,
        json={
            "data_source": "SYNTHETIC",
            "delete_node_id": "report",
            "input": {
                "rows": [{"project_name": "模拟项目", "amount": 1_200_000}],
                "fields": ["project_name", "amount"],
            },
        },
    )
    assert response.status_code == 200
    comparison = response.json()
    assert comparison["marker"] == SIMULATION_MARKER
    assert comparison["same_change"]["node_id"] == "report"
    assert comparison["direct_change"]["status"] == "FAILED"
    assert comparison["direct_change"]["formal_version_modified"] is False
    assert comparison["direct_change"]["actual_failed_run_recorded"] is True
    assert comparison["direct_change"]["run_id"]
    assert any(item["status"] == "FAILED" for item in comparison["direct_change"]["trace"])
    assert comparison["governed_change"]["prevented_formal_failure"] is True
    affected = {
        item["id"] for item in comparison["governed_change"]["impact_report"]["affected_nodes"]
    }
    assert {"report", "approval", "notify", "end"} <= affected
    current = client.get(f"/api/apps/{application['id']}/dsl", headers=auth_headers).json()
    assert "report" in {node["id"] for node in current["workflow"]["nodes"]}
    recorded = client.get(
        f"/api/runs/{comparison['direct_change']['run_id']}",
        headers=auth_headers,
    )
    assert recorded.status_code == 200
    assert recorded.json()["status"] == "FAILED"
    assert recorded.json()["mode"] == "DIRECT_FORMAL_DEMO"
    assert any(item["status"] == "FAILED" for item in recorded.json()["node_runs"])


def test_missing_historical_run_is_rejected_without_creating_runtime(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    application = _create_app(client, auth_headers)
    response = client.post(
        f"/api/apps/{application['id']}/dry-runs",
        headers=auth_headers,
        json={
            "data_source": "HISTORICAL",
            "historical_run_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 422
    with SessionLocal() as db:
        dry_runs = list(
            db.scalars(
                select(Run).where(
                    Run.application_id == application["id"],
                    Run.mode == "DRY_RUN",
                )
            )
        )
    assert dry_runs == []


def _branching_dsl() -> dict:
    raw = blank_dsl("金额分流")
    start, end = deepcopy(raw["workflow"]["nodes"])
    condition = {
        "id": "amount_gate",
        "type": "CONDITION",
        "name": "金额判断",
        "position": {"x": 260, "y": 180},
        "inputs": [{"name": "state", "data_type": "object"}],
        "outputs": [{"name": "state", "data_type": "object"}],
        "config": {"expression": "$.amount"},
    }
    approval = {
        "id": "director",
        "type": "HUMAN_APPROVAL",
        "name": "财务总监审批",
        "position": {"x": 520, "y": 80},
        "inputs": [{"name": "state", "data_type": "object"}],
        "outputs": [{"name": "state", "data_type": "object"}],
        "config": {
            "assignee_type": "ROLE",
            "assignee_role": "ADMIN",
            "timeout_hours": 24,
            "reject_target": "amount_gate",
        },
    }
    raw["workflow"] = {
        "entry": "start",
        "exits": ["end"],
        "nodes": [start, condition, approval, end],
        "edges": [
            {"id": "e-start-gate", "source": "start", "target": "amount_gate"},
            {
                "id": "e-high",
                "source": "amount_gate",
                "target": "director",
                "condition": "amount >= 1000000",
            },
            {
                "id": "e-low",
                "source": "amount_gate",
                "target": "end",
                "condition": "amount < 1000000",
            },
            {
                "id": "e-approved",
                "source": "director",
                "target": "end",
                "condition": "approval == 'approved'",
            },
            {
                "id": "e-rejected",
                "source": "director",
                "target": "amount_gate",
                "condition": "approval == 'rejected'",
            },
        ],
    }
    return raw
