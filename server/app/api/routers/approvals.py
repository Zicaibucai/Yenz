import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.database import get_db
from app.models import ApprovalTask, AuditLog, Run, utcnow
from app.schemas import ApprovalDecision
from app.services.approval_assignment import can_decide
from app.services.approval_timeout import process_approval_timeouts
from app.services.audit import audit
from app.services.runtime import runtime_manager
from app.services.security import mask_sensitive

router = APIRouter(prefix="/api/approvals", tags=["审批"])


def _approval(db: Session, approval_id: str, workspace_id: str) -> ApprovalTask:
    task = db.scalar(
        select(ApprovalTask).where(
            ApprovalTask.id == approval_id,
            ApprovalTask.workspace_id == workspace_id,
        )
    )
    if not task:
        raise HTTPException(status_code=404, detail="审批任务不存在")
    return task


def _is_overdue(task: ApprovalTask) -> bool:
    return bool(task.status == "PENDING" and task.overdue_marked_at)


def _task_payload(task: ApprovalTask) -> Dict[str, Any]:
    return {
        "id": task.id,
        "run_id": task.run_id,
        "node_id": task.node_id,
        "status": task.status,
        "title": task.title,
        "context": task.context,
        "risk_summary": task.risk_summary,
        "output_key": task.output_key,
        "original_output": task.original_output,
        "modified_output": task.modified_output,
        "assignment_type": task.assignment_type,
        "assigned_user_id": task.assigned_user_id,
        "assigned_role": task.assigned_role,
        "timeout_hours": task.timeout_hours,
        "due_at": task.due_at,
        "overdue_at": task.overdue_at,
        "reminder_sent_at": task.reminder_sent_at,
        "overdue_marked_at": task.overdue_marked_at,
        "is_overdue": _is_overdue(task),
        "decision_comment": task.decision_comment,
        "decided_by": task.decided_by,
        "created_at": task.created_at,
        "decided_at": task.decided_at,
    }


@router.get("")
def list_approvals(
    scope: Literal["all", "pending", "processed", "overdue"] = "all",
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    process_approval_timeouts(db)
    tasks = list(
        db.scalars(
            select(ApprovalTask)
            .where(ApprovalTask.workspace_id == context.workspace_id)
            .order_by(ApprovalTask.created_at.desc())
            .limit(500)
        )
    )
    if scope == "pending":
        tasks = [
            task
            for task in tasks
            if task.status == "PENDING"
            and can_decide(
                task, context.user.id, context.membership.role
            )
        ]
    elif scope == "processed":
        tasks = [
            task
            for task in tasks
            if task.status != "PENDING" and task.decided_by == context.user.id
        ]
    elif scope == "overdue":
        tasks = [
            task
            for task in tasks
            if _is_overdue(task)
            and can_decide(
                task, context.user.id, context.membership.role
            )
        ]
    tasks.sort(
        key=lambda task: (
            not _is_overdue(task),
            task.status != "PENDING",
            -_timestamp(task.created_at),
        )
    )
    return [_task_payload(task) for task in tasks]


@router.get("/export")
def export_approval_audit(
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Response:
    process_approval_timeouts(db)
    tasks = list(
        db.scalars(
            select(ApprovalTask)
            .where(ApprovalTask.workspace_id == context.workspace_id)
            .order_by(ApprovalTask.created_at.asc())
        )
    )
    task_ids = [task.id for task in tasks]
    logs = (
        list(
            db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.workspace_id == context.workspace_id,
                    AuditLog.resource_type == "approval_task",
                    AuditLog.resource_id.in_(task_ids),
                )
                .order_by(AuditLog.created_at.asc())
            )
        )
        if task_ids
        else []
    )
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "workspace_id": context.workspace_id,
        "approval_tasks": [_task_payload(task) for task in tasks],
        "audit_events": [
            {
                "id": item.id,
                "approval_id": item.resource_id,
                "action": item.action,
                "actor_id": item.actor_id,
                "detail": item.detail,
                "created_at": item.created_at,
            }
            for item in logs
        ],
    }
    return Response(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="yenz-approval-audit.json"'
        },
    )


async def _decide(
    task: ApprovalTask,
    decision: str,
    payload: ApprovalDecision,
    context: RequestContext,
    db: Session,
) -> Dict[str, bool]:
    if task.status != "PENDING":
        raise HTTPException(status_code=409, detail="审批任务已处理")
    if not can_decide(task, context.user.id, context.membership.role):
        raise HTTPException(status_code=403, detail="该任务未指派给当前用户或角色")
    if decision == "rejected" and not payload.comment.strip():
        raise HTTPException(status_code=422, detail="驳回必须填写意见")
    if decision == "rejected" and "modified_output" in payload.model_fields_set:
        raise HTTPException(status_code=422, detail="驳回时不能使用“修改后批准”")
    run = db.get(Run, task.run_id)
    if not run or run.status != "WAITING_APPROVAL":
        raise HTTPException(status_code=409, detail="关联运行不在等待审批状态")

    has_modified_output = (
        decision == "approved" and "modified_output" in payload.model_fields_set
    )
    task.status = "APPROVED" if decision == "approved" else "REJECTED"
    task.decision_comment = payload.comment.strip()
    task.modified_output = (
        mask_sensitive(payload.modified_output) if has_modified_output else None
    )
    task.decided_by = context.user.id
    task.decided_at = utcnow()
    audit_detail = {
        "run_id": run.id,
        "comment": payload.comment.strip(),
        "assignment_type": task.assignment_type,
        "assigned_user_id": task.assigned_user_id,
        "assigned_role": task.assigned_role,
        "output_key": task.output_key,
        "original_output": task.original_output,
        "modified_output": task.modified_output if has_modified_output else None,
        "modified": has_modified_output,
    }
    audit(
        db,
        f"approval.{decision}",
        "approval_task",
        context.user.id,
        context.workspace_id,
        task.id,
        audit_detail,
    )
    db.commit()
    runtime_manager.schedule_resume(
        run.id,
        {
            "decision": decision,
            "comment": payload.comment.strip(),
            "changes": payload.changes,
            "has_modified_output": has_modified_output,
            "modified_output": payload.modified_output if has_modified_output else None,
            "output_key": task.output_key,
        },
    )
    return {"success": True}


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: str,
    payload: ApprovalDecision,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    return await _decide(
        _approval(db, approval_id, context.workspace_id),
        "approved",
        payload,
        context,
        db,
    )


@router.post("/{approval_id}/reject")
async def reject(
    approval_id: str,
    payload: ApprovalDecision,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    return await _decide(
        _approval(db, approval_id, context.workspace_id),
        "rejected",
        payload,
        context,
        db,
    )


def _timestamp(value: datetime) -> float:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()
