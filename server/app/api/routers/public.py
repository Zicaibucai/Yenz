import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.domain.dsl import ApplicationDSL
from app.models import (
    Application,
    Deployment,
    Environment,
    FileRecord,
    NodeRun,
    PublishedApp,
    Run,
    WorkflowVersion,
)
from app.schemas import RunCreate, RunResponse
from app.services.approval_assignment import validate_approval_assignments
from app.services.event_broker import event_broker
from app.services.runtime import runtime_manager
from app.services.security import mask_sensitive

router = APIRouter(prefix="/api/public/apps", tags=["发布应用"])
ALLOWED_PUBLIC_EXTENSIONS = {".csv", ".xlsx"}


@dataclass
class PublicBinding:
    application_id: str
    version_id: str
    slug: str
    access_type: str
    published_by: str
    environment_id: str | None = None
    environment_name: str | None = None
    knowledge_snapshot_id: str | None = None


def _published(db: Session, slug: str) -> tuple[PublicBinding, Application, WorkflowVersion]:
    environment = db.scalar(
        select(Environment).where(
            Environment.slug == slug,
            Environment.status == "ACTIVE",
            Environment.current_version_id.is_not(None),
        )
    )
    if environment:
        deployment = db.scalar(
            select(Deployment)
            .where(
                Deployment.environment_id == environment.id,
                Deployment.status == "ACTIVE",
            )
            .order_by(Deployment.deployed_at.desc(), Deployment.created_at.desc())
        )
        binding = PublicBinding(
            application_id=environment.application_id,
            version_id=str(environment.current_version_id),
            slug=environment.slug,
            access_type=environment.access_type,
            published_by=deployment.requested_by if deployment else environment.created_by,
            environment_id=environment.id,
            environment_name=environment.name,
            knowledge_snapshot_id=(
                deployment.knowledge_snapshot_id if deployment else None
            ),
        )
        application = db.get(Application, binding.application_id)
        version = db.get(WorkflowVersion, binding.version_id)
        if not application or not version:
            raise HTTPException(status_code=404, detail="发布版本不存在")
        return binding, application, version
    published = db.scalar(
        select(PublishedApp).where(
            PublishedApp.slug == slug,
            PublishedApp.is_active.is_(True),
            PublishedApp.deleted_at.is_(None),
        )
    )
    if not published:
        raise HTTPException(status_code=404, detail="发布应用不存在或已停用")
    application = db.get(Application, published.application_id)
    version = db.get(WorkflowVersion, published.version_id)
    if not application or not version:
        raise HTTPException(status_code=404, detail="发布版本不存在")
    return (
        PublicBinding(
            application_id=published.application_id,
            version_id=published.version_id,
            slug=published.slug,
            access_type=published.access_type,
            published_by=published.published_by,
        ),
        application,
        version,
    )


def _public_run(db: Session, slug: str, run_id: str) -> Run:
    published, application, _ = _published(db, slug)
    if published.access_type != "PUBLIC":
        raise HTTPException(status_code=401, detail="该应用仅限内部登录用户运行")
    run = db.scalar(
        select(Run).where(
            Run.id == run_id,
            Run.application_id == application.id,
            Run.workspace_id == application.workspace_id,
            Run.environment_id == published.environment_id,
        )
    )
    if not run:
        raise HTTPException(status_code=404, detail="公开运行不存在")
    return run


def _run_payload(db: Session, run: Run) -> Dict[str, Any]:
    node_runs = list(
        db.scalars(
            select(NodeRun).where(NodeRun.run_id == run.id).order_by(NodeRun.created_at.asc())
        )
    )
    return {
        **RunResponse.model_validate(run).model_dump(mode="json"),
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


@router.get("/{slug}")
def published_app(slug: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    published, application, version = _published(db, slug)
    dsl = version.dsl
    return {
        "name": application.name,
        "description": application.description,
        "slug": published.slug,
        "access_type": published.access_type,
        "version_id": version.id,
        "application_id": application.id,
        "environment_id": published.environment_id,
        "environment": published.environment_name,
        "page_schema": dsl.get("page_schema", {}),
    }


@router.post("/{slug}/runs")
async def public_run(
    slug: str, payload: RunCreate, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    published, application, version = _published(db, slug)
    if published.access_type != "PUBLIC":
        raise HTTPException(status_code=401, detail="该应用仅限内部登录用户运行")
    try:
        validate_approval_assignments(
            db,
            ApplicationDSL.model_validate(version.dsl),
            application.workspace_id,
            payload.input,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    run = Run(
        application_id=application.id,
        version_id=version.id,
        workspace_id=application.workspace_id,
        status="PENDING",
        mode="FORMAL",
        input_data=mask_sensitive(payload.input),
        requested_by=published.published_by,
        environment_id=published.environment_id,
        knowledge_snapshot_id=published.knowledge_snapshot_id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    runtime_manager.schedule_start(run.id)
    return _run_payload(db, run)


@router.post("/{slug}/files", status_code=status.HTTP_201_CREATED)
async def public_upload(
    slug: str,
    upload: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    published, application, _ = _published(db, slug)
    if published.access_type != "PUBLIC":
        raise HTTPException(status_code=401, detail="该应用仅限内部登录用户上传文件")
    original_name = Path(upload.filename or "upload").name
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_PUBLIC_EXTENSIONS:
        raise HTTPException(status_code=415, detail="公开应用仅支持 CSV 和 XLSX")
    content = await upload.read()
    settings = get_settings()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"文件不能超过 {settings.max_upload_mb}MB")
    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4()}{extension}"
    (storage / stored_name).write_bytes(content)
    record = FileRecord(
        workspace_id=application.workspace_id,
        uploaded_by=published.published_by,
        original_name=original_name,
        stored_name=stored_name,
        content_type=upload.content_type or "application/octet-stream",
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "id": record.id,
        "name": record.original_name,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
    }


@router.get("/{slug}/runs/{run_id}")
def get_public_run(slug: str, run_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    return _run_payload(db, _public_run(db, slug, run_id))


@router.get("/{slug}/runs/{run_id}/events")
async def public_run_events(
    slug: str, run_id: str, db: Session = Depends(get_db)
) -> StreamingResponse:
    run = _public_run(db, slug, run_id)

    async def stream() -> AsyncIterator[str]:
        yield f"event: snapshot\ndata: {json.dumps({'run_id': run.id, 'status': run.status}, ensure_ascii=False)}\n\n"
        iterator = event_broker.subscribe(run.id).__aiter__()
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


@router.get("/{slug}/runs/{run_id}/report", response_class=PlainTextResponse)
def public_report(
    slug: str, run_id: str, db: Session = Depends(get_db)
) -> PlainTextResponse:
    run = _public_run(db, slug, run_id)
    if run.status != "SUCCEEDED":
        raise HTTPException(status_code=409, detail="只有成功运行可以下载报告")
    result = run.output_data.get("result", "")
    report = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
    return PlainTextResponse(
        report,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="yenz-report-{run.id[:8]}.md"'},
    )
