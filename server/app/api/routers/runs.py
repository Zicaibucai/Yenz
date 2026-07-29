import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.database import get_db
from app.domain.dsl import ApplicationDSL
from app.models import Application, NodeRun, Run, WorkflowVersion
from app.schemas import RunCreate, RunResponse, RunResume
from app.services.approval_assignment import validate_approval_assignments
from app.services.audit import audit
from app.services.event_broker import event_broker
from app.services.runtime import runtime_manager
from app.services.security import mask_sensitive

router = APIRouter(tags=["运行"])


def _run(db: Session, run_id: str, workspace_id: str) -> Run:
    run = db.scalar(select(Run).where(Run.id == run_id, Run.workspace_id == workspace_id))
    if not run:
        raise HTTPException(status_code=404, detail="运行不存在")
    return run


@router.post("/api/apps/{app_id}/runs", response_model=RunResponse, status_code=201)
async def create_run(
    app_id: str,
    payload: RunCreate,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Run:
    application = db.scalar(
        select(Application).where(
            Application.id == app_id,
            Application.workspace_id == context.workspace_id,
            Application.deleted_at.is_(None),
        )
    )
    if not application or not application.current_version_id:
        raise HTTPException(status_code=404, detail="应用或工作流版本不存在")
    version = db.get(WorkflowVersion, application.current_version_id)
    if not version:
        raise HTTPException(status_code=409, detail="当前版本不存在")
    try:
        validate_approval_assignments(
            db,
            ApplicationDSL.model_validate(version.dsl),
            context.workspace_id,
            payload.input,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    run = Run(
        application_id=application.id,
        version_id=version.id,
        workspace_id=context.workspace_id,
        status="PENDING",
        mode=payload.mode,
        input_data=mask_sensitive(payload.input),
        requested_by=context.user.id,
    )
    db.add(run)
    db.flush()
    audit(
        db,
        "run.create",
        "run",
        context.user.id,
        context.workspace_id,
        run.id,
        {"mode": payload.mode, "version_id": version.id},
    )
    db.commit()
    db.refresh(run)
    try:
        runtime_manager.schedule_start(run.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return run


@router.get("/api/runs/{run_id}")
def get_run(
    run_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    run = _run(db, run_id, context.workspace_id)
    node_runs = list(
        db.scalars(
            select(NodeRun).where(NodeRun.run_id == run.id).order_by(NodeRun.created_at.asc())
        )
    )
    bound_version = db.get(WorkflowVersion, run.version_id)
    latest_version_number = db.scalar(
        select(func.max(WorkflowVersion.version_number)).where(
            WorkflowVersion.application_id == run.application_id
        )
    )
    bound_version_number = bound_version.version_number if bound_version else None
    return {
        **RunResponse.model_validate(run).model_dump(mode="json"),
        "version_context": {
            "bound_version_id": run.version_id,
            "bound_version_number": bound_version_number,
            "latest_version_number": latest_version_number,
            "has_newer_version": bool(
                bound_version_number
                and latest_version_number
                and latest_version_number > bound_version_number
            ),
        },
        "node_runs": [
            {
                "id": item.id,
                "node_id": item.node_id,
                "node_type": item.node_type,
                "node_name": item.node_name,
                "status": item.status,
                "input": item.input_data,
                "output": item.output_data,
                "error": item.error,
                "duration_ms": item.duration_ms,
                "attempt": item.attempt,
            }
            for item in node_runs
        ],
    }


@router.get("/api/runs/{run_id}/events")
async def run_events(
    run_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    run = _run(db, run_id, context.workspace_id)

    async def stream() -> AsyncIterator[str]:
        yield f"event: snapshot\ndata: {json.dumps({'run_id': run.id, 'status': run.status}, ensure_ascii=False)}\n\n"
        iterator = event_broker.subscribe(run_id).__aiter__()
        while True:
            try:
                event = await asyncio.wait_for(iterator.__anext__(), timeout=15)
                event_type = str(event.get("type", "message"))
                yield f"event: {event_type}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
                if event.get("status") in {
                    "WAITING_APPROVAL",
                    "SUCCEEDED",
                    "FAILED",
                    "CANCELLED",
                }:
                    return
            except asyncio.TimeoutError:
                yield ": heartbeat\n\n"
            except StopAsyncIteration:
                return

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/runs/{run_id}/cancel")
async def cancel_run(
    run_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    run = _run(db, run_id, context.workspace_id)
    if run.status in {"SUCCEEDED", "FAILED", "CANCELLED"}:
        raise HTTPException(status_code=409, detail="运行已结束")
    await runtime_manager.cancel(run.id)
    audit(db, "run.cancel", "run", context.user.id, context.workspace_id, run.id)
    db.commit()
    return {"success": True}


@router.post("/api/runs/{run_id}/resume")
async def resume_run(
    run_id: str,
    payload: RunResume,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    run = _run(db, run_id, context.workspace_id)
    if run.status not in {"FAILED", "WAITING_APPROVAL"}:
        raise HTTPException(status_code=409, detail="当前运行不可恢复")
    decision = (
        {"decision": payload.decision, "comment": payload.comment, "changes": payload.changes}
        if run.status == "WAITING_APPROVAL" and payload.decision
        else None
    )
    if run.status == "WAITING_APPROVAL" and not decision:
        raise HTTPException(status_code=422, detail="审批恢复需要 decision")
    if (
        run.status == "WAITING_APPROVAL"
        and payload.decision == "rejected"
        and not payload.comment.strip()
    ):
        raise HTTPException(status_code=422, detail="驳回必须填写意见")
    runtime_manager.schedule_resume(run.id, decision)
    audit(
        db,
        "run.resume",
        "run",
        context.user.id,
        context.workspace_id,
        run.id,
        {"from_status": run.status},
    )
    db.commit()
    return {"success": True}


@router.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
def download_report(
    run_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    run = _run(db, run_id, context.workspace_id)
    if run.status != "SUCCEEDED":
        raise HTTPException(status_code=409, detail="只有成功运行可以下载报告")
    result = run.output_data.get("result", "")
    report = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
    return PlainTextResponse(
        report,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="yenz-report-{run.id[:8]}.md"'},
    )
