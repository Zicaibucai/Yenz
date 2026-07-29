from __future__ import annotations

from typing import Any, Dict, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.dsl import ApplicationDSL, NodeType, WorkflowNode
from app.models import ApprovalTask, WorkspaceMember
from app.repositories.workspace import ROLE_LEVEL

ASSIGNMENT_TYPES = {"FIXED_USER", "ROLE", "REQUESTER_SELECT"}


def validate_approval_assignments(
    db: Session,
    dsl: ApplicationDSL,
    workspace_id: str,
    run_input: Dict[str, Any],
) -> None:
    for node in dsl.workflow.nodes:
        if node.type != NodeType.HUMAN_APPROVAL:
            continue
        resolve_assignment(db, node, workspace_id, run_input)


def resolve_assignment(
    db: Session,
    node: WorkflowNode,
    workspace_id: str,
    run_input: Dict[str, Any],
) -> Tuple[str, str | None, str | None]:
    assignment_type = str(
        node.config.get("assignee_type", node.config.get("assignment_type", "ROLE"))
    ).upper()
    if assignment_type not in ASSIGNMENT_TYPES:
        raise ValueError(f"审批节点“{node.name}”的审批人策略无效")
    if assignment_type == "ROLE":
        role = str(node.config.get("assignee_role", "EDITOR")).upper()
        if role not in ROLE_LEVEL:
            raise ValueError(f"审批节点“{node.name}”的审批角色无效: {role}")
        return assignment_type, None, role

    if assignment_type == "FIXED_USER":
        user_id = str(node.config.get("assignee_user_id", "")).strip()
        if not user_id or not _member_exists(db, workspace_id, user_id):
            raise ValueError(f"审批节点“{node.name}”指定的固定用户不存在")
        return assignment_type, user_id, None

    selections = run_input.get("approval_assignees", {})
    user_id = (
        selections.get(node.id)
        if isinstance(selections, dict)
        else None
    ) or run_input.get(f"{node.id}_approver_id")
    if not user_id or not _member_exists(db, workspace_id, str(user_id)):
        raise ValueError(
            f"审批节点“{node.name}”要求发起人从工作区成员中选择审批人"
        )
    return assignment_type, str(user_id), None


def can_decide(task: ApprovalTask, user_id: str, member_role: str) -> bool:
    if member_role == "ADMIN":
        return True
    if task.assigned_user_id:
        return task.assigned_user_id == user_id
    required = task.assigned_role or "EDITOR"
    return ROLE_LEVEL.get(member_role, 0) >= ROLE_LEVEL.get(required, 99)


def _member_exists(db: Session, workspace_id: str, user_id: str) -> bool:
    return bool(
        db.scalar(
            select(WorkspaceMember.id).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
        )
    )
