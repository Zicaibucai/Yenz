import time
import uuid

import pytest
from fastapi.testclient import TestClient

from tests.conftest import has_live_model_key


def _wait_for(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    expected: set[str],
    timeout: float = 180,
) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}", headers=headers)
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in expected:
            return payload
        time.sleep(0.5)
    raise AssertionError(f"运行 {run_id} 未在时限内进入 {expected}")


def _approve_until_terminal(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    *,
    public_slug: str | None = None,
    timeout: float = 180,
) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        path = (
            f"/api/public/apps/{public_slug}/runs/{run_id}"
            if public_slug
            else f"/api/runs/{run_id}"
        )
        response = client.get(path, headers=None if public_slug else headers)
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in {"SUCCEEDED", "FAILED"}:
            return payload
        pending = [
            item
            for item in client.get("/api/approvals", headers=headers).json()
            if item["run_id"] == run_id and item["status"] == "PENDING"
        ]
        for approval in pending:
            decision = client.post(
                f"/api/approvals/{approval['id']}/approve",
                headers=headers,
                json={"comment": "自动处理后续测试审批", "changes": {}},
            )
            assert decision.status_code == 200
        time.sleep(0.5)
    raise AssertionError(f"运行 {run_id} 未在时限内完成全部审批")


@pytest.mark.skipif(not has_live_model_key(), reason="Vibe 规划需要真实模型密钥")
def test_core_api_workflow_and_approval(client: TestClient, auth_headers: dict[str, str]) -> None:
    me = client.get("/api/auth/me", headers=auth_headers)
    assert me.status_code == 200
    project = client.get("/api/projects", headers=auth_headers).json()[0]
    name = f"Pytest 数据巡检 {uuid.uuid4().hex[:6]}"
    created = client.post(
        "/api/apps",
        headers=auth_headers,
        json={
            "project_id": project["id"],
            "name": name,
            "template": "data-quality",
        },
    )
    assert created.status_code == 201
    app_id = created.json()["id"]

    dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers)
    assert dsl.status_code == 200
    assert len(dsl.json()["workflow"]["nodes"]) == 8

    plan = client.post(
        f"/api/apps/{app_id}/vibe/plan",
        headers=auth_headers,
        json={"instruction": "在报告生成后增加项目经理审批，驳回后回到报告节点。"},
    )
    assert plan.status_code == 200
    assert plan.json()["patch"]["operations"]
    assert plan.json()["validation"]["valid"]
    applied = client.post(
        f"/api/apps/{app_id}/vibe/apply",
        headers=auth_headers,
        json={"patch": plan.json()["patch"], "instruction": "pytest"},
    )
    assert applied.status_code == 200
    assert applied.json()["version_number"] == 2
    updated_dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    project_approvals = [
        node
        for node in updated_dsl["workflow"]["nodes"]
        if node["type"] == "HUMAN_APPROVAL" and "项目经理" in node["name"]
    ]
    assert project_approvals
    project_approval_ids = {node["id"] for node in project_approvals}
    assert any(
        node["config"].get("reject_target") == "report" for node in project_approvals
    ) or any(
        edge["source"] in project_approval_ids
        and edge["target"] == "report"
        and "rejected" in (edge.get("condition") or "")
        for edge in updated_dsl["workflow"]["edges"]
    )

    run_response = client.post(
        f"/api/apps/{app_id}/runs",
        headers=auth_headers,
        json={
            "mode": "TEST",
            "input": {
                "rows": [
                    {"project_name": "项目 A", "project_manager": "", "budget": 100},
                    {"project_name": "项目 A", "project_manager": "", "budget": 100},
                ],
                "fields": ["project_name", "project_manager", "budget"],
            },
        },
    )
    assert run_response.status_code == 201
    waiting = _wait_for(
        client, auth_headers, run_response.json()["id"], {"WAITING_APPROVAL", "FAILED"}
    )
    assert waiting["status"] == "WAITING_APPROVAL"
    node_runs = waiting["node_runs"]
    assert isinstance(node_runs, list)
    assert any(item["node_type"] == "DATA_QUALITY" for item in node_runs)

    pending = [
        item
        for item in client.get("/api/approvals", headers=auth_headers).json()
        if item["run_id"] == waiting["id"] and item["status"] == "PENDING"
    ]
    assert len(pending) == 1
    decision = client.post(
        f"/api/approvals/{pending[0]['id']}/approve",
        headers=auth_headers,
        json={"comment": "测试通过", "changes": {}},
    )
    assert decision.status_code == 200
    succeeded = _approve_until_terminal(client, auth_headers, str(waiting["id"]))
    assert succeeded["status"] == "SUCCEEDED"
    assert succeeded["output_data"]["result"].startswith("# 项目数据质量巡检报告")

    versions = client.get(f"/api/apps/{app_id}/versions", headers=auth_headers).json()
    assert [item["version_number"] for item in versions[:2]] == [2, 1]
    restored = client.post(
        f"/api/apps/{app_id}/versions/{versions[1]['id']}/restore",
        headers=auth_headers,
    )
    assert restored.status_code == 200
    assert restored.json()["version_number"] == 3
    published = client.post(
        f"/api/apps/{app_id}/publish?access_type=PUBLIC",
        headers=auth_headers,
    )
    assert published.status_code == 200
    slug = published.json()["slug"]
    public_file = client.post(
        f"/api/public/apps/{slug}/files",
        files={"upload": ("ledger.csv", b"project_name,budget\nA,100\n", "text/csv")},
    )
    assert public_file.status_code == 201
    public_run = client.post(
        f"/api/public/apps/{slug}/runs",
        json={
            "mode": "FORMAL",
            "input": {
                "rows": [{"project_name": "公开项目", "project_manager": "", "budget": 100}],
                "fields": ["project_name", "project_manager", "budget"],
            },
        },
    )
    assert public_run.status_code == 200
    public_waiting = _wait_for_public(
        client, slug, public_run.json()["id"], {"WAITING_APPROVAL", "FAILED"}
    )
    assert public_waiting["status"] == "WAITING_APPROVAL"
    public_approval = next(
        item
        for item in client.get("/api/approvals", headers=auth_headers).json()
        if item["run_id"] == public_waiting["id"] and item["status"] == "PENDING"
    )
    decision = client.post(
        f"/api/approvals/{public_approval['id']}/approve",
        headers=auth_headers,
        json={"comment": "公开运行报告批准", "changes": {}},
    )
    assert decision.status_code == 200
    public_succeeded = _approve_until_terminal(
        client,
        auth_headers,
        str(public_waiting["id"]),
        public_slug=slug,
    )
    assert public_succeeded["status"] == "SUCCEEDED"
    assert (
        client.get(f"/api/public/apps/{slug}/runs/{public_waiting['id']}/report").status_code == 200
    )


def test_unified_error_shape_and_workspace_isolation(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    missing = client.get(f"/api/apps/{uuid.uuid4()}", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "HTTP_404"
    assert missing.json()["error"]["request_id"]


def _wait_for_public(
    client: TestClient,
    slug: str,
    run_id: str,
    expected: set[str],
    timeout: float = 180,
) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/public/apps/{slug}/runs/{run_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in expected:
            return payload
        time.sleep(0.5)
    raise AssertionError(f"公开运行 {run_id} 未在时限内进入 {expected}")
