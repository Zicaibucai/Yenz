from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.database import get_db
from app.models import Application, ApprovalTask, PublishedApp, Run

router = APIRouter(prefix="/api/dashboard", tags=["工作台"])


@router.get("/summary")
def dashboard_summary(
    context: RequestContext = Depends(get_context), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    runs = list(
        db.scalars(
            select(Run)
            .where(Run.workspace_id == context.workspace_id)
            .order_by(Run.created_at.desc())
            .limit(8)
        )
    )
    total = (
        db.scalar(select(func.count(Run.id)).where(Run.workspace_id == context.workspace_id)) or 0
    )
    succeeded = (
        db.scalar(
            select(func.count(Run.id)).where(
                Run.workspace_id == context.workspace_id, Run.status == "SUCCEEDED"
            )
        )
        or 0
    )
    published = (
        db.scalar(
            select(func.count(PublishedApp.id))
            .join(Application, PublishedApp.application_id == Application.id)
            .where(
                Application.workspace_id == context.workspace_id,
                PublishedApp.is_active.is_(True),
                PublishedApp.deleted_at.is_(None),
            )
        )
        or 0
    )
    approvals = (
        db.scalar(
            select(func.count(ApprovalTask.id)).where(
                ApprovalTask.workspace_id == context.workspace_id,
                ApprovalTask.status == "PENDING",
            )
        )
        or 0
    )
    durations = [
        int((run.finished_at - run.started_at).total_seconds() * 1000)
        for run in runs
        if run.finished_at and run.started_at
    ]
    return {
        "metrics": {
            "calls": total,
            "success_rate": round((succeeded / total) * 100, 1) if total else 100.0,
            "avg_duration_ms": round(sum(durations) / len(durations)) if durations else 0,
            "published_apps": published,
            "pending_approvals": approvals,
        },
        "recent_runs": [
            {
                "id": run.id,
                "application_id": run.application_id,
                "status": run.status,
                "created_at": run.created_at,
                "duration_ms": int((run.finished_at - run.started_at).total_seconds() * 1000)
                if run.finished_at and run.started_at
                else None,
            }
            for run in runs
        ],
    }
