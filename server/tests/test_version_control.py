from __future__ import annotations

import json
import subprocess
import sys
import uuid
from copy import deepcopy
from pathlib import Path

from fastapi.testclient import TestClient

from app.services.dsl_diff import readable_change_summary, structured_diff
from app.services.dsl_merge import three_way_merge
from app.services.dsl_service import parse_and_validate
from app.services.templates import blank_dsl, data_quality_dsl


def _node(raw: dict, node_id: str) -> dict:
    return next(item for item in raw["workflow"]["nodes"] if item["id"] == node_id)


def _simple_graph() -> dict:
    raw = blank_dsl("合并语义测试")
    raw["workflow"]["nodes"] = [
        _basic_node("start", "START", outputs=[{"name": "value", "data_type": "any"}]),
        _basic_node(
            "a",
            "TRANSFORM",
            inputs=[{"name": "value", "data_type": "any"}],
            outputs=[{"name": "value", "data_type": "any"}],
        ),
        _basic_node(
            "b",
            "TRANSFORM",
            inputs=[{"name": "value", "data_type": "any"}],
            outputs=[{"name": "value", "data_type": "any"}],
        ),
        _basic_node("end", "END", inputs=[{"name": "value", "data_type": "any"}]),
    ]
    raw["workflow"]["edges"] = [
        {"id": "e-start-a", "source": "start", "target": "a"},
        {"id": "e-start-b", "source": "start", "target": "b"},
        {"id": "e-a-end", "source": "a", "target": "end"},
        {"id": "e-b-end", "source": "b", "target": "end"},
    ]
    return raw


def _basic_node(
    node_id: str,
    node_type: str,
    *,
    inputs: list | None = None,
    outputs: list | None = None,
    config: dict | None = None,
) -> dict:
    return {
        "id": node_id,
        "type": node_type,
        "name": node_id,
        "position": {"x": 0, "y": 0},
        "inputs": inputs or [],
        "outputs": outputs or [],
        "config": config or {},
    }


def test_structured_diff_groups_nodes_edges_and_fields() -> None:
    before = data_quality_dsl()
    after = deepcopy(before)
    _node(after, "report")["config"]["format"] = "json"
    after["workflow"]["nodes"].append(
        _basic_node("archive", "NOTIFICATION", config={"message": "完成"})
    )
    after["workflow"]["edges"].append(
        {"id": "e-archive", "source": "notify", "target": "archive"}
    )

    diff = structured_diff(before, after)
    assert [item["id"] for item in diff["nodes"]["added"]] == ["archive"]
    report_change = next(item for item in diff["nodes"]["modified"] if item["id"] == "report")
    assert report_change["changes"] == [
        {"field": "config.format", "before": "markdown", "after": "json"}
    ]
    assert diff["counts"]["edges_added"] == 1
    assert "修改节点" in readable_change_summary(before, after)


def test_three_way_merge_auto_merges_different_nodes_and_resolves_field_conflict() -> None:
    base = data_quality_dsl()
    ours = deepcopy(base)
    theirs = deepcopy(base)
    _node(ours, "report")["config"]["format"] = "html"
    _node(theirs, "explain")["config"]["temperature"] = 0.7

    result = three_way_merge(base, ours, theirs)
    assert not result["has_conflicts"]
    assert _node(result["merged_dsl"], "report")["config"]["format"] == "html"
    assert _node(result["merged_dsl"], "explain")["config"]["temperature"] == 0.7

    _node(theirs, "report")["config"]["format"] = "docx"
    conflict_result = three_way_merge(base, ours, theirs)
    conflict = next(
        item
        for item in conflict_result["text_conflicts"]
        if item["entity_id"] == "report" and item["field"] == "config.format"
    )
    assert conflict["conflict_type"] == "FIELD"
    assert conflict["base_value"] == "markdown"
    assert conflict["ours_value"] == "html"
    assert conflict["theirs_value"] == "docx"

    resolved = three_way_merge(
        base,
        ours,
        theirs,
        [{"conflict_id": conflict["id"], "choice": "theirs"}],
    )
    assert resolved["all_text_conflicts_resolved"]
    assert _node(resolved["merged_dsl"], "report")["config"]["format"] == "docx"


def test_three_way_merge_reports_delete_modify_conflict() -> None:
    base = data_quality_dsl()
    ours = deepcopy(base)
    theirs = deepcopy(base)
    ours["workflow"]["nodes"] = [
        item for item in ours["workflow"]["nodes"] if item["id"] != "explain"
    ]
    ours["workflow"]["edges"] = [
        item
        for item in ours["workflow"]["edges"]
        if item["source"] != "explain" and item["target"] != "explain"
    ]
    _node(theirs, "explain")["name"] = "解释异常"

    result = three_way_merge(base, ours, theirs)
    conflict = next(item for item in result["text_conflicts"] if item["entity_id"] == "explain")
    assert conflict["conflict_type"] == "DELETE_MODIFY"
    assert conflict["ours_value"] is None


def test_semantic_merge_detects_dangling_reference_and_type_mismatch() -> None:
    base = blank_dsl("语义冲突")
    base["workflow"]["nodes"].insert(
        1,
        _basic_node(
            "worker",
            "TRANSFORM",
            inputs=[{"name": "input", "data_type": "object"}],
            outputs=[{"name": "result", "data_type": "object"}],
        ),
    )
    base["workflow"]["edges"] = [
        {"id": "e-start-worker", "source": "start", "target": "worker"},
        {"id": "e-worker-end", "source": "worker", "target": "end"},
    ]
    ours = deepcopy(base)
    ours["workflow"]["nodes"] = [
        item for item in ours["workflow"]["nodes"] if item["id"] != "worker"
    ]
    ours["workflow"]["edges"] = [
        {"id": "e-direct", "source": "start", "target": "end"}
    ]
    theirs = deepcopy(base)
    theirs["workflow"]["nodes"].insert(
        -1,
        _basic_node(
            "consumer",
            "TRANSFORM",
            config={"source_node_id": "worker"},
        ),
    )
    result = three_way_merge(base, ours, theirs)
    assert any(
        item["semantic_type"] == "DANGLING_REFERENCE"
        for item in result["semantic_conflicts"]
    )

    typed_base = blank_dsl("类型冲突")
    _node(typed_base, "start")["outputs"][0]["data_type"] = "any"
    typed_base["workflow"]["edges"][0].update(
        {"source_port": "input", "target_port": "result"}
    )
    typed_ours = deepcopy(typed_base)
    typed_theirs = deepcopy(typed_base)
    _node(typed_ours, "start")["outputs"][0]["data_type"] = "string"
    _node(typed_theirs, "end")["inputs"][0]["data_type"] = "number"
    assert parse_and_validate(typed_ours)[1].valid
    assert parse_and_validate(typed_theirs)[1].valid
    typed_result = three_way_merge(typed_base, typed_ours, typed_theirs)
    assert any(
        item["semantic_type"] == "TYPE_MISMATCH"
        for item in typed_result["semantic_conflicts"]
    )


def test_semantic_merge_detects_new_cycle_unreachable_and_broken_approval() -> None:
    base = _simple_graph()
    ours = deepcopy(base)
    theirs = deepcopy(base)
    next(item for item in ours["workflow"]["edges"] if item["id"] == "e-a-end")[
        "target"
    ] = "b"
    next(item for item in theirs["workflow"]["edges"] if item["id"] == "e-b-end")[
        "target"
    ] = "a"
    assert parse_and_validate(ours)[1].valid
    assert parse_and_validate(theirs)[1].valid
    cycle_result = three_way_merge(base, ours, theirs)
    assert any(
        item["semantic_type"] == "CYCLE"
        for item in cycle_result["semantic_conflicts"]
    )

    unreachable_base = _simple_graph()
    unreachable_base["workflow"]["edges"].extend(
        [
            {"id": "e-a-b", "source": "a", "target": "b"},
            {"id": "e-b-a", "source": "b", "target": "a"},
        ]
    )
    # Use two independent entry links: either one keeps the strongly connected pair reachable.
    unreachable_ours = deepcopy(unreachable_base)
    unreachable_theirs = deepcopy(unreachable_base)
    unreachable_ours["workflow"]["edges"] = [
        edge
        for edge in unreachable_ours["workflow"]["edges"]
        if edge["id"] != "e-start-a"
    ]
    unreachable_theirs["workflow"]["edges"] = [
        edge
        for edge in unreachable_theirs["workflow"]["edges"]
        if edge["id"] != "e-start-b"
    ]
    unreachable_result = three_way_merge(
        unreachable_base, unreachable_ours, unreachable_theirs
    )
    assert any(
        item["semantic_type"] == "ENTRY_UNREACHABLE"
        for item in unreachable_result["semantic_conflicts"]
    )

    approval_base = blank_dsl("审批链")
    approval_base["workflow"]["nodes"].insert(
        1, _basic_node("approval", "HUMAN_APPROVAL")
    )
    approval_base["workflow"]["edges"] = [
        {"id": "e-start-approval", "source": "start", "target": "approval"},
        {"id": "e-approval-end", "source": "approval", "target": "end"},
    ]
    approval_ours = deepcopy(approval_base)
    approval_theirs = deepcopy(approval_base)
    approval_ours["workflow"]["edges"].append(
        {"id": "e-extra", "source": "start", "target": "end"}
    )
    approval_theirs["workflow"]["edges"] = [
        edge
        for edge in approval_theirs["workflow"]["edges"]
        if edge["id"] != "e-approval-end"
    ]
    approval_result = three_way_merge(
        approval_base, approval_ours, approval_theirs
    )
    assert any(
        item["semantic_type"] == "APPROVAL_CHAIN_BROKEN"
        for item in approval_result["semantic_conflicts"]
    )


def test_branch_dag_merge_diff_import_export_api(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    project = client.get("/api/projects", headers=auth_headers).json()[0]
    created = client.post(
        "/api/apps",
        headers=auth_headers,
        json={
            "project_id": project["id"],
            "name": f"分支集成测试 {uuid.uuid4().hex[:6]}",
            "template": "blank",
        },
    )
    assert created.status_code == 201
    app_id = created.json()["id"]
    versions = client.get(f"/api/apps/{app_id}/versions", headers=auth_headers).json()
    assert len(versions) == 1
    base_version = versions[0]
    branches = client.get(f"/api/apps/{app_id}/branches", headers=auth_headers)
    assert branches.status_code == 200
    main = branches.json()[0]
    assert main["name"] == "main" and main["is_current"]

    experiment_response = client.post(
        f"/api/apps/{app_id}/branches",
        headers=auth_headers,
        json={"name": "experiment", "from_version_id": base_version["id"]},
    )
    assert experiment_response.status_code == 201
    experiment = experiment_response.json()
    switched = client.post(
        f"/api/apps/{app_id}/branches/{experiment['id']}/switch",
        headers=auth_headers,
    )
    assert switched.status_code == 200
    experiment_dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    experiment_dsl["application"]["description"] = "experiment description"
    saved_experiment = client.put(
        f"/api/apps/{app_id}/dsl",
        headers=auth_headers,
        json=experiment_dsl,
    )
    assert saved_experiment.status_code == 200

    assert (
        client.post(
            f"/api/apps/{app_id}/branches/{main['id']}/switch",
            headers=auth_headers,
        ).status_code
        == 200
    )
    main_dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    main_dsl["application"]["icon"] = "git-branch"
    saved_main = client.put(
        f"/api/apps/{app_id}/dsl",
        headers=auth_headers,
        json=main_dsl,
    )
    assert saved_main.status_code == 200

    merge_payload = {
        "source_branch_id": experiment["id"],
        "target_branch_id": main["id"],
        "resolutions": [],
        "summary": "合并实验分支",
    }
    preview = client.post(
        f"/api/apps/{app_id}/merge/preview",
        headers=auth_headers,
        json=merge_payload,
    )
    assert preview.status_code == 200
    assert not preview.json()["has_conflicts"]
    merged = client.post(
        f"/api/apps/{app_id}/merge",
        headers=auth_headers,
        json=merge_payload,
    )
    assert merged.status_code == 200
    assert len(merged.json()["parent_version_ids"]) == 2

    diff = client.get(
        f"/api/apps/{app_id}/versions/diff",
        headers=auth_headers,
        params={
            "from_version_id": base_version["id"],
            "to_version_id": merged.json()["version_id"],
        },
    )
    assert diff.status_code == 200
    assert diff.json()["diff"]["document_changes"]

    exported = client.get(
        f"/api/apps/{app_id}/dsl/export",
        headers=auth_headers,
    )
    assert exported.status_code == 200
    assert exported.text.endswith("\n")
    assert list(json.loads(exported.text)) == sorted(json.loads(exported.text))

    invalid = json.loads(exported.text)
    invalid["workflow"]["edges"].append(
        {"id": "e-end-start", "source": "end", "target": "start"}
    )
    rejected_import = client.post(
        f"/api/apps/{app_id}/dsl/import",
        headers=auth_headers,
        json=invalid,
    )
    assert rejected_import.status_code == 422


def test_cli_export_validate_and_diff(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    target = tmp_path / "target.json"
    exported = tmp_path / "normalized.json"
    report = tmp_path / "diff.json"
    before = blank_dsl("CLI")
    after = deepcopy(before)
    after["application"]["description"] = "changed"
    source.write_text(json.dumps(before, ensure_ascii=False), encoding="utf-8")
    target.write_text(json.dumps(after, ensure_ascii=False), encoding="utf-8")
    script = Path(__file__).parents[1] / "scripts" / "workflow_dsl_ci.py"

    export_result = subprocess.run(
        [sys.executable, str(script), "export", str(source), str(exported)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert export_result.returncode == 0
    assert exported.read_text(encoding="utf-8").endswith("\n")

    validate_result = subprocess.run(
        [sys.executable, str(script), "validate", str(exported)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert validate_result.returncode == 0
    assert json.loads(validate_result.stdout)["valid"]

    diff_result = subprocess.run(
        [
            sys.executable,
            str(script),
            "diff",
            str(source),
            str(target),
            "--output",
            str(report),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert diff_result.returncode == 0
    assert json.loads(report.read_text(encoding="utf-8"))["diff"]["document_changes"]
