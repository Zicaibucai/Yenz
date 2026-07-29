from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import RequestContext, require_min_role
from app.config import get_settings
from app.database import get_db
from app.domain.dsl import ApplicationDSL
from app.domain.modeling import (
    EntityExtraction,
    ExtractedEntity,
    RelationshipExtraction,
)
from app.domain.patches import WorkflowPatch
from app.models import Application, DocumentModelingSession, Project
from app.services.audit import audit
from app.services.deployment_service import ensure_default_environments
from app.services.document_modeling import (
    SUPPORTED_DOCUMENT_EXTENSIONS,
    compile_modeling_patch,
    document_sha256,
    extract_entities,
    extract_relationships,
    parse_document,
    patch_items,
    selected_patch,
    understandable_error,
)
from app.services.dsl_service import apply_patch, validate_semantics
from app.services.model_provider import ProviderError, get_workspace_model_provider
from app.services.templates import blank_dsl
from app.services.version_control import initialize_application_version

router = APIRouter(prefix="/api/apps/modeling", tags=["AI 文档建模"])


class EntityConfirmation(BaseModel):
    selected_entity_ids: list[str] = Field(min_length=1, max_length=80)


class RelationshipConfirmation(BaseModel):
    selected_step_ids: list[str] = Field(min_length=2, max_length=30)
    selected_relation_ids: list[str] = Field(min_length=1, max_length=50)


class PatchConfirmation(BaseModel):
    selected_item_ids: list[str] = Field(min_length=1, max_length=100)


class RetryRequest(BaseModel):
    pass_name: Literal["entities", "relationships", "patch"] | None = None


def _session(db: Session, session_id: str, workspace_id: str) -> DocumentModelingSession:
    item = db.scalar(
        select(DocumentModelingSession).where(
            DocumentModelingSession.id == session_id,
            DocumentModelingSession.workspace_id == workspace_id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="文档建模会话不存在")
    return item


def _project(db: Session, project_id: str, workspace_id: str) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _payload(item: DocumentModelingSession) -> Dict[str, Any]:
    patch = item.patch_draft
    return {
        "id": item.id,
        "project_id": item.project_id,
        "application_name": item.application_name,
        "domain": item.domain,
        "document_name": item.document_name,
        "document_sha256": item.document_sha256,
        "status": item.status,
        "entities": item.entities,
        "confirmed_entities": item.confirmed_entities,
        "relationships": item.relationships,
        "confirmed_relationships": item.confirmed_relationships,
        "patch": patch,
        "patch_items": (patch_items(WorkflowPatch.model_validate(patch)) if patch else []),
        "preview_dsl": item.preview_dsl,
        "validation": item.validation,
        "last_error": item.last_error,
        "application_id": item.application_id,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_modeling_session(
    project_id: str = Form(...),
    application_name: str = Form(..., min_length=1, max_length=160),
    domain: Literal["procurement", "reimbursement"] = Form(...),
    upload: UploadFile = File(...),
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _project(db, project_id, context.workspace_id)
    original_name = Path(upload.filename or "document").name
    extension = Path(original_name).suffix.lower()
    if extension not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise HTTPException(status_code=422, detail="仅支持 docx、pdf、txt、md 文档")
    maximum = get_settings().max_upload_mb * 1024 * 1024
    content = await upload.read(maximum + 1)
    if not content:
        raise HTTPException(status_code=422, detail="上传文档为空")
    if len(content) > maximum:
        raise HTTPException(
            status_code=413,
            detail=f"文档不能超过 {get_settings().max_upload_mb}MB",
        )
    try:
        segments = parse_document(content, original_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    session_item = DocumentModelingSession(
        workspace_id=context.workspace_id,
        project_id=project_id,
        created_by=context.user.id,
        application_name=application_name.strip(),
        domain=domain,
        document_name=original_name,
        content_type=upload.content_type or "application/octet-stream",
        storage_path="pending",
        document_sha256=document_sha256(content),
        segments=[item.model_dump(mode="json") for item in segments],
        status="UPLOADED",
    )
    db.add(session_item)
    db.flush()
    modeling_dir = Path(get_settings().storage_dir) / "modeling"
    modeling_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(original_name).stem)[:60]
    stored_path = modeling_dir / f"{session_item.id}-{safe_stem or 'document'}{extension}"
    stored_path.write_bytes(content)
    session_item.storage_path = str(stored_path)
    db.commit()
    await _run_entities(db, session_item, context.workspace_id)
    return _payload(session_item)


@router.get("/sessions/{session_id}")
def get_modeling_session(
    session_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return _payload(_session(db, session_id, context.workspace_id))


@router.get("/sessions")
def list_modeling_sessions(
    project_id: str | None = None,
    unfinished_only: bool = True,
    limit: int = Query(default=10, ge=1, le=50),
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> list[Dict[str, Any]]:
    query = select(DocumentModelingSession).where(
        DocumentModelingSession.workspace_id == context.workspace_id,
        DocumentModelingSession.created_by == context.user.id,
    )
    if project_id:
        _project(db, project_id, context.workspace_id)
        query = query.where(DocumentModelingSession.project_id == project_id)
    if unfinished_only:
        query = query.where(DocumentModelingSession.status != "CONFIRMED")
    items = db.scalars(
        query.order_by(DocumentModelingSession.updated_at.desc()).limit(limit)
    ).all()
    return [_payload(item) for item in items]


@router.post("/sessions/{session_id}/entities/confirm")
async def confirm_entities(
    session_id: str,
    payload: EntityConfirmation,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    item = _session(db, session_id, context.workspace_id)
    if not item.entities:
        raise HTTPException(status_code=409, detail="实体抽取尚未成功")
    extraction = EntityExtraction.model_validate(item.entities)
    by_id = {entity.id: entity for entity in extraction.items}
    unknown = sorted(set(payload.selected_entity_ids) - set(by_id))
    if unknown:
        raise HTTPException(status_code=422, detail=f"实体不存在: {', '.join(unknown)}")
    item.confirmed_entities = [
        by_id[entity_id].model_dump(mode="json") for entity_id in payload.selected_entity_ids
    ]
    item.relationships = None
    item.confirmed_relationships = None
    item.patch_draft = None
    item.preview_dsl = None
    item.validation = None
    item.last_error = None
    item.status = "ENTITIES_CONFIRMED"
    db.commit()
    await _run_relationships(db, item, context.workspace_id)
    return _payload(item)


@router.post("/sessions/{session_id}/relationships/confirm")
async def confirm_relationships(
    session_id: str,
    payload: RelationshipConfirmation,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    item = _session(db, session_id, context.workspace_id)
    if not item.relationships:
        raise HTTPException(status_code=409, detail="流转关系抽取尚未成功")
    extracted = RelationshipExtraction.model_validate(item.relationships)
    steps = {step.id: step for step in extracted.steps}
    relations = {relation.id: relation for relation in extracted.relations}
    unknown_steps = sorted(set(payload.selected_step_ids) - set(steps))
    unknown_relations = sorted(set(payload.selected_relation_ids) - set(relations))
    if unknown_steps or unknown_relations:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "确认项不存在",
                "steps": unknown_steps,
                "relations": unknown_relations,
            },
        )
    try:
        confirmed = RelationshipExtraction(
            steps=[steps[item_id] for item_id in payload.selected_step_ids],
            relations=[relations[item_id] for item_id in payload.selected_relation_ids],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    item.confirmed_relationships = confirmed.model_dump(mode="json")
    item.patch_draft = None
    item.preview_dsl = None
    item.validation = None
    item.last_error = None
    item.status = "RELATIONSHIPS_CONFIRMED"
    db.commit()
    await _run_patch(db, item, context.workspace_id)
    return _payload(item)


@router.post("/sessions/{session_id}/confirm")
def confirm_modeling_patch(
    session_id: str,
    payload: PatchConfirmation,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    item = _session(db, session_id, context.workspace_id)
    if item.application_id:
        application = db.get(Application, item.application_id)
        if not application:
            raise HTTPException(status_code=409, detail="已确认应用不存在")
        return {"application": _application_payload(application), "session": _payload(item)}
    if item.status != "PATCH_READY" or not item.patch_draft:
        raise HTTPException(status_code=409, detail="DSL Patch 草稿尚未通过校验")
    patch = WorkflowPatch.model_validate(item.patch_draft)
    selected = selected_patch(patch, set(payload.selected_item_ids))
    base = ApplicationDSL.model_validate(
        blank_dsl(
            item.application_name,
            f"由《{item.document_name}》起草；经人工确认后入库。",
        )
    )
    try:
        candidate = apply_patch(base, selected)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "所选高/低置信度项无法组成有效流程，请调整勾选后重试",
                "errors": [str(exc)],
            },
        ) from exc
    candidate = candidate.model_copy(
        update={
            "application": candidate.application.model_copy(
                update={
                    "app_type": "BUSINESS_PROCESS",
                    "description": (
                        f"依据《{item.document_name}》起草的"
                        f"{'采购' if item.domain == 'procurement' else '报销'}流程"
                    ),
                }
            )
        }
    )
    validation = validate_semantics(candidate)
    if not validation.valid:
        raise HTTPException(
            status_code=422,
            detail={"message": "DSL 语义校验失败", **validation.as_dict()},
        )
    application = Application(
        workspace_id=context.workspace_id,
        project_id=item.project_id,
        name=item.application_name,
        description=candidate.application.description,
        app_type="BUSINESS_PROCESS",
        created_by=context.user.id,
    )
    db.add(application)
    db.flush()
    version = initialize_application_version(
        db,
        application,
        candidate,
        context.user.id,
        selected.summary,
    )
    ensure_default_environments(db, application, context.user.id)
    item.status = "CONFIRMED"
    item.application_id = application.id
    item.preview_dsl = candidate.model_dump(mode="json")
    item.validation = validation.as_dict()
    audit(
        db,
        "modeling.confirm",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        version.id,
        {
            "session_id": item.id,
            "document_name": item.document_name,
            "document_sha256": item.document_sha256,
            "domain": item.domain,
            "selected_item_ids": payload.selected_item_ids,
        },
    )
    db.commit()
    db.refresh(application)
    return {"application": _application_payload(application), "session": _payload(item)}


@router.post("/sessions/{session_id}/retry")
async def retry_modeling_pass(
    session_id: str,
    payload: RetryRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    item = _session(db, session_id, context.workspace_id)
    now = datetime.now(item.updated_at.tzinfo or timezone.utc)
    updated_at = item.updated_at
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    stale_before = now - timedelta(minutes=10)
    if (
        item.status
        in {
            "UPLOADED",
            "EXTRACTING_ENTITIES",
            "ENTITIES_CONFIRMED",
            "EXTRACTING_RELATIONSHIPS",
            "RELATIONSHIPS_CONFIRMED",
            "COMPILING_PATCH",
        }
        and updated_at >= stale_before
    ):
        raise HTTPException(status_code=409, detail="当前建模步骤仍在运行，请稍后查看进度")
    pass_name = payload.pass_name or {
        "ENTITY_FAILED": "entities",
        "RELATION_FAILED": "relationships",
        "PATCH_FAILED": "patch",
        **(
            {
                "UPLOADED": "entities",
                "EXTRACTING_ENTITIES": "entities",
                "ENTITIES_CONFIRMED": "relationships",
                "EXTRACTING_RELATIONSHIPS": "relationships",
                "RELATIONSHIPS_CONFIRMED": "patch",
                "COMPILING_PATCH": "patch",
            }
            if updated_at < stale_before
            else {}
        ),
    }.get(item.status)
    if pass_name == "entities":
        await _run_entities(db, item, context.workspace_id)
    elif pass_name == "relationships":
        if not item.confirmed_entities:
            raise HTTPException(status_code=409, detail="请先确认实体")
        await _run_relationships(db, item, context.workspace_id)
    elif pass_name == "patch":
        if not item.confirmed_relationships:
            raise HTTPException(status_code=409, detail="请先确认流转关系")
        await _run_patch(db, item, context.workspace_id)
    else:
        raise HTTPException(status_code=409, detail="当前会话没有可重试的失败步骤")
    return _payload(item)


async def _run_entities(
    db: Session,
    item: DocumentModelingSession,
    workspace_id: str,
) -> None:
    segments = _segments(item)
    item.status = "EXTRACTING_ENTITIES"
    item.last_error = None
    db.commit()
    provider = get_workspace_model_provider(db, workspace_id)
    try:
        result = await asyncio.wait_for(
            extract_entities(
                provider,
                item.document_name,
                item.domain,
                segments,
            ),
            timeout=get_settings().modeling_pass_timeout_seconds,
        )
        item.entities = result.model_dump(mode="json")
        item.status = "ENTITIES_READY"
        _clear_last_error(item)
    except asyncio.TimeoutError:
        item.status = "ENTITY_FAILED"
        item.last_error = _timeout_error("entities", segments)
    except asyncio.CancelledError:
        item.status = "ENTITY_FAILED"
        item.last_error = _cancelled_error("entities", segments)
        raise
    except Exception as exc:
        item.status = "ENTITY_FAILED"
        item.last_error = understandable_error("entities", exc, segments)
    finally:
        await _close_provider(provider)
        db.commit()


async def _run_relationships(
    db: Session,
    item: DocumentModelingSession,
    workspace_id: str,
) -> None:
    segments = _segments(item)
    entities = [ExtractedEntity.model_validate(raw) for raw in (item.confirmed_entities or [])]
    item.status = "EXTRACTING_RELATIONSHIPS"
    item.last_error = None
    db.commit()
    provider = get_workspace_model_provider(db, workspace_id)
    try:
        result = await asyncio.wait_for(
            extract_relationships(
                provider,
                item.document_name,
                item.domain,
                segments,
                entities,
            ),
            timeout=get_settings().modeling_pass_timeout_seconds,
        )
        item.relationships = result.model_dump(mode="json")
        item.status = "RELATIONSHIPS_READY"
        _clear_last_error(item)
    except asyncio.TimeoutError:
        item.status = "RELATION_FAILED"
        item.last_error = _timeout_error("relationships", segments)
    except asyncio.CancelledError:
        item.status = "RELATION_FAILED"
        item.last_error = _cancelled_error("relationships", segments)
        raise
    except Exception as exc:
        item.status = "RELATION_FAILED"
        item.last_error = understandable_error("relationships", exc, segments)
    finally:
        await _close_provider(provider)
        db.commit()


async def _run_patch(
    db: Session,
    item: DocumentModelingSession,
    workspace_id: str,
) -> None:
    segments = _segments(item)
    entities = [ExtractedEntity.model_validate(raw) for raw in (item.confirmed_entities or [])]
    relationships = RelationshipExtraction.model_validate(item.confirmed_relationships)
    item.status = "COMPILING_PATCH"
    item.last_error = None
    db.commit()
    provider = get_workspace_model_provider(db, workspace_id)
    try:
        patch, preview, validation = await asyncio.wait_for(
            compile_modeling_patch(
                provider,
                item.application_name,
                item.document_name,
                item.domain,
                segments,
                entities,
                relationships,
            ),
            timeout=get_settings().modeling_pass_timeout_seconds,
        )
        item.patch_draft = patch.model_dump(mode="json")
        item.preview_dsl = preview.model_dump(mode="json")
        item.validation = validation
        item.status = "PATCH_READY"
        _clear_last_error(item)
    except asyncio.TimeoutError:
        item.status = "PATCH_FAILED"
        item.last_error = _timeout_error("patch", segments)
    except asyncio.CancelledError:
        item.status = "PATCH_FAILED"
        item.last_error = _cancelled_error("patch", segments)
        raise
    except Exception as exc:
        item.status = "PATCH_FAILED"
        item.last_error = understandable_error("patch", exc, segments)
    finally:
        await _close_provider(provider)
        db.commit()


def _cancelled_error(pass_name: str, segments: Any) -> dict[str, Any]:
    return understandable_error(
        pass_name,
        ProviderError(
            "页面连接已中断，本趟结果未入库；此前人工确认内容已保留，可直接重试本趟。",
            "request_cancelled",
        ),
        segments,
    )


def _timeout_error(pass_name: str, segments: Any) -> dict[str, Any]:
    seconds = int(get_settings().modeling_pass_timeout_seconds)
    return understandable_error(
        pass_name,
        ProviderError(
            f"本趟建模超过 {seconds} 秒，已停止继续等待；此前确认结果已保留，可直接重试本趟。",
            "pass_timeout",
        ),
        segments,
    )


async def _close_provider(provider: Any) -> None:
    try:
        await asyncio.shield(provider.aclose())
    except asyncio.CancelledError:
        # The durable session state is committed by the caller even when the
        # browser navigates away while the provider connection is closing.
        pass


def _clear_last_error(item: DocumentModelingSession) -> None:
    item.last_error = None
    flag_modified(item, "last_error")


def _segments(item: DocumentModelingSession):
    from app.domain.modeling import DocumentSegment

    return [DocumentSegment.model_validate(raw) for raw in item.segments]


def _application_payload(application: Application) -> Dict[str, Any]:
    return {
        "id": application.id,
        "workspace_id": application.workspace_id,
        "project_id": application.project_id,
        "name": application.name,
        "description": application.description,
        "app_type": application.app_type,
        "status": application.status,
        "current_version_id": application.current_version_id,
        "current_branch_id": application.current_branch_id,
        "created_at": application.created_at,
        "updated_at": application.updated_at,
    }
