from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.domain.dsl import NodeType, Position, WorkflowNode
from app.models import ApprovalTask, User
from app.services.approval_assignment import resolve_assignment
from app.services.approval_timeout import process_approval_timeouts


def _create_data_app(
    client: TestClient, headers: dict[str, str], suffix: str
) -> str:
    project = client.get("/api/projects", headers=headers).json()[0]
    response = client.post(
        "/api/apps",
        headers=headers,
        json={
            "project_id": project["id"],
            "name": f"审批治理 {suffix} {uuid.uuid4().hex[:6]}",
            "template": "data-quality",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _start_run(
    client: TestClient,
    headers: dict[str, str],
    app_id: str,
    extra_input: dict | None = None,
) -> dict:
    payload = {
        "rows": [
            {"project_name": "A", "project_manager": "", "budget": 100},
            {"project_name": "A", "project_manager": "", "budget": 100},
        ],
        "fields": ["project_name", "project_manager", "budget"],
        **(extra_input or {}),
    }
    response = client.post(
        f"/api/apps/{app_id}/runs",
        headers=headers,
        json={"mode": "TEST", "input": payload},
    )
    assert response.status_code == 201
    return _wait_run(client, headers, response.json()["id"], {"WAITING_APPROVAL", "FAILED"})


def _wait_run(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    expected: set[str],
    timeout: float = 8,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}", headers=headers)
        assert response.status_code == 200
        if response.json()["status"] in expected:
            return response.json()
        time.sleep(0.05)
    raise AssertionError(f"运行 {run_id} 未进入 {expected}")


def _pending_for_run(
    client: TestClient, headers: dict[str, str], run_id: str
) -> dict:
    return next(
        item
        for item in client.get("/api/approvals", headers=headers).json()
        if item["run_id"] == run_id and item["status"] == "PENDING"
    )


def _wait_for_new_pending(
    client: TestClient,
    headers: dict[str, str],
    run_id: str,
    previous_id: str,
    timeout: float = 8,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        matches = [
            item
            for item in client.get("/api/approvals", headers=headers).json()
            if item["run_id"] == run_id
            and item["status"] == "PENDING"
            and item["id"] != previous_id
        ]
        if matches:
            return matches[0]
        time.sleep(0.05)
    raise AssertionError("驳回后未生成新的审批任务")


def test_rejection_requires_comment_and_feedback_reenters_context(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app_id = _create_data_app(client, auth_headers, "驳回反馈")
    waiting = _start_run(client, auth_headers, app_id)
    assert waiting["status"] == "WAITING_APPROVAL"
    approval = _pending_for_run(client, auth_headers, waiting["id"])

    empty_rejection = client.post(
        f"/api/approvals/{approval['id']}/reject",
        headers=auth_headers,
        json={"comment": "", "changes": {}},
    )
    assert empty_rejection.status_code == 422
    assert "必须填写意见" in empty_rejection.json()["error"]["message"]

    rejected = client.post(
        f"/api/approvals/{approval['id']}/reject",
        headers=auth_headers,
        json={"comment": "报告缺少预算异常原因，请补充", "changes": {}},
    )
    assert rejected.status_code == 200
    second = _wait_for_new_pending(
        client, auth_headers, waiting["id"], approval["id"]
    )
    feedback = second["context"]["approval_feedback"]
    assert feedback["comment"] == "报告缺少预算异常原因，请补充"
    assert feedback["approval_node_id"] == "approval"
    assert feedback["previous_output"]

    approved = client.post(
        f"/api/approvals/{second['id']}/approve",
        headers=auth_headers,
        json={"comment": "修改符合要求", "changes": {}},
    )
    assert approved.status_code == 200
    assert _wait_run(
        client, auth_headers, waiting["id"], {"SUCCEEDED", "FAILED"}
    )["status"] == "SUCCEEDED"


def test_approve_with_modified_output_changes_flow_and_exports_audit(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app_id = _create_data_app(client, auth_headers, "修改后批准")
    waiting = _start_run(client, auth_headers, app_id)
    approval = _pending_for_run(client, auth_headers, waiting["id"])
    assert approval["output_key"] == "report"
    assert str(approval["original_output"]).startswith("# 项目数据质量巡检报告")

    modified = "# 审批人修订后的正式报告\n\n已补充控制说明。"
    decision = client.post(
        f"/api/approvals/{approval['id']}/approve",
        headers=auth_headers,
        json={"comment": "修订标题后批准", "modified_output": modified},
    )
    assert decision.status_code == 200
    succeeded = _wait_run(
        client, auth_headers, waiting["id"], {"SUCCEEDED", "FAILED"}
    )
    assert succeeded["status"] == "SUCCEEDED"
    assert succeeded["output_data"]["result"] == modified

    processed = client.get(
        "/api/approvals?scope=processed", headers=auth_headers
    ).json()
    handled = next(item for item in processed if item["id"] == approval["id"])
    assert handled["modified_output"] == modified
    exported = client.get("/api/approvals/export", headers=auth_headers)
    assert exported.status_code == 200
    trail = json.loads(exported.text)
    task = next(
        item for item in trail["approval_tasks"] if item["id"] == approval["id"]
    )
    assert task["original_output"] != task["modified_output"]
    event = next(
        item
        for item in trail["audit_events"]
        if item["approval_id"] == approval["id"]
        and item["action"] == "approval.approved"
    )
    assert event["detail"]["modified"] is True


def test_timeout_reminder_overdue_filter_and_assignment_strategies(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app_id = _create_data_app(client, auth_headers, "超时")
    waiting = _start_run(client, auth_headers, app_id)
    approval = _pending_for_run(client, auth_headers, waiting["id"])
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        task = db.get(ApprovalTask, approval["id"])
        assert task
        task.due_at = now - timedelta(minutes=1)
        task.overdue_at = now + timedelta(hours=1)
        db.commit()
        result = process_approval_timeouts(db, now)
        assert result == {"reminded": 1, "overdue": 0}
        db.refresh(task)
        assert task.reminder_sent_at
        task.overdue_at = now - timedelta(seconds=1)
        db.commit()
        result = process_approval_timeouts(db, now)
        assert result == {"reminded": 0, "overdue": 1}

    overdue = client.get(
        "/api/approvals?scope=overdue", headers=auth_headers
    ).json()
    assert overdue[0]["id"] == approval["id"]
    assert overdue[0]["is_overdue"]

    me = client.get("/api/auth/me", headers=auth_headers).json()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.id == me["user"]["id"]))
        assert user
        role_node = _approval_node({"assignee_type": "ROLE", "assignee_role": "EDITOR"})
        assert resolve_assignment(
            db, role_node, me["workspace_id"], {}
        ) == ("ROLE", None, "EDITOR")
        fixed_node = _approval_node(
            {"assignee_type": "FIXED_USER", "assignee_user_id": user.id}
        )
        assert resolve_assignment(
            db, fixed_node, me["workspace_id"], {}
        ) == ("FIXED_USER", user.id, None)
        selected_node = _approval_node({"assignee_type": "REQUESTER_SELECT"})
        assert resolve_assignment(
            db,
            selected_node,
            me["workspace_id"],
            {"approval_assignees": {"approval": user.id}},
        ) == ("REQUESTER_SELECT", user.id, None)

    # Clean up the waiting run so it does not remain active for later publish-count tests.
    assert client.post(
        f"/api/approvals/{approval['id']}/approve",
        headers=auth_headers,
        json={"comment": "超时后补充审批"},
    ).status_code == 200


def test_requester_selection_validation_and_old_version_runtime_context(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    app_id = _create_data_app(client, auth_headers, "版本解耦")
    me = client.get("/api/auth/me", headers=auth_headers).json()
    dsl = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    approval_node = next(
        item for item in dsl["workflow"]["nodes"] if item["id"] == "approval"
    )
    approval_node["config"]["assignee_type"] = "REQUESTER_SELECT"
    saved = client.put(f"/api/apps/{app_id}/dsl", headers=auth_headers, json=dsl)
    assert saved.status_code == 200

    missing = client.post(
        f"/api/apps/{app_id}/runs",
        headers=auth_headers,
        json={
            "mode": "TEST",
            "input": {
                "rows": [{"project_name": "A", "budget": 1}],
                "fields": ["project_name", "budget"],
            },
        },
    )
    assert missing.status_code == 422
    assert "发起人" in missing.json()["error"]["message"]

    waiting = _start_run(
        client,
        auth_headers,
        app_id,
        {"approval_assignees": {"approval": me["user"]["id"]}},
    )
    task = _pending_for_run(client, auth_headers, waiting["id"])
    assert task["assignment_type"] == "REQUESTER_SELECT"
    assert task["assigned_user_id"] == me["user"]["id"]

    latest = client.get(f"/api/apps/{app_id}/dsl", headers=auth_headers).json()
    latest["application"]["description"] = "运行开始后的新版本"
    new_version = client.put(
        f"/api/apps/{app_id}/dsl", headers=auth_headers, json=latest
    )
    assert new_version.status_code == 200
    run_detail = client.get(f"/api/runs/{waiting['id']}", headers=auth_headers).json()
    assert run_detail["version_context"]["bound_version_number"] == 2
    assert run_detail["version_context"]["latest_version_number"] == 3
    assert run_detail["version_context"]["has_newer_version"]

    impact = client.get(
        f"/api/apps/{app_id}/publish/impact", headers=auth_headers
    ).json()
    assert impact["running_old_instances"]["count"] == 1
    assert impact["running_old_instances"]["version_numbers"] == [2]

    assert client.post(
        f"/api/approvals/{task['id']}/approve",
        headers=auth_headers,
        json={"comment": "旧版本实例继续完成"},
    ).status_code == 200


def _approval_node(config: dict) -> WorkflowNode:
    return WorkflowNode(
        id="approval",
        type=NodeType.HUMAN_APPROVAL,
        name="审批",
        position=Position(x=0, y=0),
        config=config,
    )
