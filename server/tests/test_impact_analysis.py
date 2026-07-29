from __future__ import annotations

import uuid
from copy import deepcopy

from fastapi.testclient import TestClient

from app.domain.dsl import WorkflowEdge, WorkflowNode
from app.domain.patches import PatchOperation, WorkflowPatch
from app.services.impact_analysis import analyze_impact
from app.services.templates import blank_dsl, data_quality_dsl


def test_modified_node_reports_all_downstream_references_environments_and_tests() -> None:
    before = data_quality_dsl()
    before["variables"].append(
        {
            "name": "REPORT_SCORE",
            "data_type": "number",
            "default": "{{ nodes.report.output.score }}",
            "scope": "application",
        }
    )
    before["tests"][0]["assertions"][0]["path"] = "$.report.score"
    after = deepcopy(before)
    report = next(
        item for item in after["workflow"]["nodes"] if item["id"] == "report"
    )
    report["config"]["format"] = "json"

    impact = analyze_impact(
        before,
        after,
        environments=[
            {
                "id": "prod",
                "name": "生产环境",
                "version_id": "v1",
                "access_type": "INTERNAL",
            }
        ],
    )

    assert impact["changed_nodes"] == [
        {
            "id": "report",
            "name": "生成数据质量报告",
            "type": "REPORT_GENERATOR",
            "change_type": "MODIFIED",
        }
    ]
    affected = {item["id"] for item in impact["affected_nodes"]}
    assert {"report", "approval", "notify", "end"} <= affected
    assert any(
        item["owner_type"] == "variable"
        and item["referenced_node_id"] == "report"
        for item in impact["references"]
    )
    assert impact["tests"][0]["id"] == "dq-smoke"
    assert impact["environments"][0]["name"] == "生产环境"
    assert impact["risk"]["level"] == "HIGH"
    assert impact["risk"]["approval_involved"]


def test_delete_add_and_edge_change_compute_union_graph_downstream() -> None:
    before = data_quality_dsl()
    delete = WorkflowPatch(
        operations=[PatchOperation(op="delete_node", node_id="explain")],
        summary="删除解释节点",
    )
    deleted = analyze_impact(before, patch=delete)
    affected = {item["id"] for item in deleted["affected_nodes"]}
    assert {"explain", "report", "approval", "notify", "end"} <= affected
    assert deleted["changed_nodes"][0]["change_type"] == "DELETED"

    add = WorkflowPatch(
        operations=[
            PatchOperation(
                op="add_node",
                node=WorkflowNode(
                    id="archive",
                    type="NOTIFICATION",
                    name="归档通知",
                    position={"x": 0, "y": 0},
                    config={"message": "done"},
                ),
            )
        ],
        summary="新增归档节点",
    )
    added = analyze_impact(before, patch=add)
    assert [item["id"] for item in added["affected_nodes"]] == ["archive"]
    assert added["risk"]["level"] == "LOW"

    edge_change = WorkflowPatch(
        operations=[
            PatchOperation(
                op="update_edge",
                edge_id="e4",
                changes={"target": "approval"},
            )
        ],
        summary="跳过报告节点",
    )
    edge_impact = analyze_impact(before, patch=edge_change)
    assert edge_impact["changed_edges"][0]["changed_fields"] == ["target"]
    assert {"explain", "report", "approval", "notify", "end"} <= {
        item["id"] for item in edge_impact["affected_nodes"]
    }


def test_cycle_detection_and_three_risk_bands_are_deterministic() -> None:
    before = blank_dsl("循环检测")
    cycle_patch = WorkflowPatch(
        operations=[
            PatchOperation(
                op="add_edge",
                edge=WorkflowEdge(id="e-end-start", source="end", target="start"),
            )
        ],
        summary="增加循环边",
    )
    cycle = analyze_impact(before, patch=cycle_patch)
    assert cycle["graph_findings"]["introduced_cycles"]
    assert cycle["risk"]["level"] == "HIGH"
    assert any("循环" in reason for reason in cycle["risk"]["reasons"])

    graph = blank_dsl("风险分级")
    graph["workflow"]["nodes"] = [
        _node("start", "START"),
        _node("a", "TRANSFORM"),
        _node("b", "TRANSFORM"),
        _node("end", "END"),
    ]
    graph["workflow"]["edges"] = [
        {"id": "e1", "source": "start", "target": "a"},
        {"id": "e2", "source": "a", "target": "b"},
        {"id": "e3", "source": "b", "target": "end"},
    ]
    after = deepcopy(graph)
    next(item for item in after["workflow"]["nodes"] if item["id"] == "a")[
        "name"
    ] = "changed"
    medium = analyze_impact(graph, after)
    assert medium["risk"]["level"] == "MEDIUM"
    assert medium["risk"]["affected_node_count"] == 3

    low_after = deepcopy(graph)
    next(item for item in low_after["workflow"]["nodes"] if item["id"] == "end")[
        "name"
    ] = "changed"
    low = analyze_impact(graph, low_after)
    assert low["risk"]["level"] == "LOW"
    assert low["risk"]["affected_node_count"] == 1


def test_impact_is_automatically_embedded_in_patch_merge_and_publish_preflight(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    import pytest

    from tests.conftest import has_live_model_key

    if not has_live_model_key():
        pytest.skip("Vibe Patch 预检路径需要真实模型密钥")
    project = client.get("/api/projects", headers=auth_headers).json()[0]
    created = client.post(
        "/api/apps",
        headers=auth_headers,
        json={
            "project_id": project["id"],
            "name": f"影响分析集成 {uuid.uuid4().hex[:6]}",
            "template": "data-quality",
        },
    )
    assert created.status_code == 201
    app_id = created.json()["id"]
    versions = client.get(f"/api/apps/{app_id}/versions", headers=auth_headers).json()
    main = client.get(f"/api/apps/{app_id}/branches", headers=auth_headers).json()[0]
    experiment = client.post(
        f"/api/apps/{app_id}/branches",
        headers=auth_headers,
        json={"name": "impact-experiment", "from_version_id": versions[0]["id"]},
    ).json()

    patch_plan = client.post(
        f"/api/apps/{app_id}/vibe/plan",
        headers=auth_headers,
        json={"instruction": "把数据负责人审核重命名为财务审批"},
    )
    assert patch_plan.status_code == 200
    assert patch_plan.json()["impact_report"]["risk"]["level"] == "HIGH"

    merge_preview = client.post(
        f"/api/apps/{app_id}/merge/preview",
        headers=auth_headers,
        json={
            "source_branch_id": experiment["id"],
            "target_branch_id": main["id"],
            "resolutions": [],
        },
    )
    assert merge_preview.status_code == 200
    assert "impact_report" in merge_preview.json()

    publish_impact = client.get(
        f"/api/apps/{app_id}/publish/impact",
        headers=auth_headers,
    )
    assert publish_impact.status_code == 200
    assert publish_impact.json()["to_version_number"] == 1
    assert publish_impact.json()["impact_report"]["environments"][0]["name"] == "当前发布"
    published = client.post(
        f"/api/apps/{app_id}/publish",
        headers=auth_headers,
    )
    assert published.status_code == 200
    assert published.json()["impact_report"]["report_id"] == publish_impact.json()[
        "impact_report"
    ]["report_id"]


def _node(node_id: str, node_type: str) -> dict:
    return {
        "id": node_id,
        "type": node_type,
        "name": node_id,
        "position": {"x": 0, "y": 0},
        "inputs": [],
        "outputs": [],
        "config": {},
    }
