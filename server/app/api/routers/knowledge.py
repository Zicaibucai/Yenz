from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context, require_min_role
from app.config import get_settings
from app.database import get_db
from app.models import (
    Application,
    KnowledgeDocument,
    KnowledgeSnapshot,
    WorkflowVersion,
    utcnow,
)
from app.services.audit import audit
from app.services.document_modeling import (
    SUPPORTED_DOCUMENT_EXTENSIONS,
    parse_document,
)
from app.services.knowledge import (
    create_knowledge_snapshot,
    rechunk_document,
    search_knowledge,
    search_knowledge_semantic,
    validate_split_config,
)

router = APIRouter(prefix="/api/apps", tags=["知识库"])


class RechunkRequest(BaseModel):
    split_strategy: Literal["PARAGRAPH", "FIXED", "MARKDOWN_HEADING"]
    chunk_size: int = Field(default=800, ge=100, le=4000)
    overlap: int = Field(default=100, ge=0, le=3999)


class KnowledgeSearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    filters: Dict[str, Any] = Field(default_factory=dict)
    snapshot_id: str | None = None


class SnapshotRequest(BaseModel):
    version_id: str | None = None


def _application(db: Session, app_id: str, workspace_id: str) -> Application:
    item = db.scalar(
        select(Application).where(
            Application.id == app_id,
            Application.workspace_id == workspace_id,
            Application.deleted_at.is_(None),
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="应用不存在")
    return item


def _document(
    db: Session, application: Application, document_id: str
) -> KnowledgeDocument:
    item = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.application_id == application.id,
            KnowledgeDocument.deleted_at.is_(None),
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="知识文档不存在")
    return item


def _payload(item: KnowledgeDocument) -> Dict[str, Any]:
    return {
        "id": item.id,
        "application_id": item.application_id,
        "original_name": item.original_name,
        "content_type": item.content_type,
        "sha256": item.sha256,
        "tags": item.tags or [],
        "source_date": item.source_date,
        "split_strategy": item.split_strategy,
        "chunk_size": item.chunk_size,
        "overlap": item.overlap,
        "status": item.status,
        "chunk_count": item.chunk_count,
        "indexed_at": item.indexed_at,
        "created_at": item.created_at,
    }


@router.get("/{app_id}/knowledge/documents")
def list_documents(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> list[Dict[str, Any]]:
    application = _application(db, app_id, context.workspace_id)
    return [
        _payload(item)
        for item in db.scalars(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.application_id == application.id,
                KnowledgeDocument.deleted_at.is_(None),
            )
            .order_by(KnowledgeDocument.created_at.desc())
        )
    ]


@router.post(
    "/{app_id}/knowledge/documents", status_code=status.HTTP_201_CREATED
)
async def upload_document(
    app_id: str,
    upload: UploadFile = File(...),
    tags: str = Form(default=""),
    source_date: str | None = Form(default=None),
    split_strategy: Literal[
        "PARAGRAPH", "FIXED", "MARKDOWN_HEADING"
    ] = Form(default="PARAGRAPH"),
    chunk_size: int = Form(default=800),
    overlap: int = Form(default=100),
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    original_name = Path(upload.filename or "document").name
    if Path(original_name).suffix.lower() not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise HTTPException(status_code=415, detail="仅支持 pdf、docx、txt、md")
    try:
        validate_split_config(split_strategy, chunk_size, overlap)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    content = await upload.read()
    if len(content) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"文件不能超过 {get_settings().max_upload_mb}MB",
        )
    try:
        segments = parse_document(content, original_name)
        parsed_date = (
            datetime.fromisoformat(source_date).replace(tzinfo=None)
            if source_date
            else None
        )
        parsed_tags = _tags(tags)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    checksum = hashlib.sha256(content).hexdigest()
    duplicate = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.application_id == application.id,
            KnowledgeDocument.sha256 == checksum,
            KnowledgeDocument.deleted_at.is_(None),
        )
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="该文档已存在于当前知识库")
    text = (
        _decode_plain_text(content)
        if Path(original_name).suffix.lower() in {".txt", ".md"}
        else "\n\n".join(segment.text for segment in segments)
    )
    item = KnowledgeDocument(
        workspace_id=context.workspace_id,
        application_id=application.id,
        original_name=original_name,
        content_type=upload.content_type or "application/octet-stream",
        content=text,
        sha256=checksum,
        tags=parsed_tags,
        source_date=parsed_date,
        split_strategy=split_strategy,
        chunk_size=chunk_size,
        overlap=overlap,
        status="INDEXING",
        uploaded_by=context.user.id,
    )
    db.add(item)
    db.flush()
    rechunk_document(db, item, split_strategy, chunk_size, overlap)
    audit(
        db,
        "knowledge.document.upload",
        "knowledge_document",
        context.user.id,
        context.workspace_id,
        item.id,
        {
            "application_id": application.id,
            "sha256": checksum,
            "split_strategy": split_strategy,
            "chunk_count": item.chunk_count,
        },
    )
    db.commit()
    return _payload(item)


@router.post("/{app_id}/knowledge/documents/{document_id}/rechunk")
def rechunk(
    app_id: str,
    document_id: str,
    payload: RechunkRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    item = _document(db, application, document_id)
    try:
        rechunk_document(
            db,
            item,
            payload.split_strategy,
            payload.chunk_size,
            payload.overlap,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(
        db,
        "knowledge.document.rechunk",
        "knowledge_document",
        context.user.id,
        context.workspace_id,
        item.id,
        {
            "split_strategy": payload.split_strategy,
            "chunk_size": payload.chunk_size,
            "overlap": payload.overlap,
            "chunk_count": item.chunk_count,
        },
    )
    db.commit()
    return _payload(item)


@router.delete(
    "/{app_id}/knowledge/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_document(
    app_id: str,
    document_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Response:
    application = _application(db, app_id, context.workspace_id)
    item = _document(db, application, document_id)
    item.deleted_at = utcnow()
    item.status = "DELETED"
    audit(
        db,
        "knowledge.document.delete",
        "knowledge_document",
        context.user.id,
        context.workspace_id,
        item.id,
        {"application_id": application.id},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{app_id}/knowledge/search")
async def search(
    app_id: str,
    payload: KnowledgeSearchRequest,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    try:
        results = await search_knowledge_semantic(
            db,
            application.id,
            payload.question,
            top_k=payload.top_k,
            filters=payload.filters,
            snapshot_id=payload.snapshot_id,
        )
        retrieval_mode = "SEMANTIC" if results is not None else "TERM"
        if results is None:
            results = search_knowledge(
                db,
                application.id,
                payload.question,
                top_k=payload.top_k,
                filters=payload.filters,
                snapshot_id=payload.snapshot_id,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "question": payload.question,
        "filters": payload.filters,
        "snapshot_id": payload.snapshot_id,
        "retrieval_mode": retrieval_mode,
        "results": results,
    }


@router.get("/{app_id}/knowledge/snapshots")
def list_snapshots(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> list[Dict[str, Any]]:
    application = _application(db, app_id, context.workspace_id)
    return [
        {
            "id": item.id,
            "version_id": item.version_id,
            "sha256": item.sha256,
            "document_count": len(item.documents or []),
            "chunk_count": len(item.chunks or []),
            "created_at": item.created_at,
        }
        for item in db.scalars(
            select(KnowledgeSnapshot)
            .where(KnowledgeSnapshot.application_id == application.id)
            .order_by(KnowledgeSnapshot.created_at.desc())
        )
    ]


@router.post("/{app_id}/knowledge/snapshots", status_code=201)
def create_snapshot(
    app_id: str,
    payload: SnapshotRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    version_id = payload.version_id or application.current_version_id
    version = db.get(WorkflowVersion, version_id) if version_id else None
    if not version or version.application_id != application.id:
        raise HTTPException(status_code=404, detail="版本不存在")
    item = create_knowledge_snapshot(
        db, application.id, version.id, context.user.id
    )
    audit(
        db,
        "knowledge.snapshot.create",
        "knowledge_snapshot",
        context.user.id,
        context.workspace_id,
        item.id,
        {
            "application_id": application.id,
            "version_id": version.id,
            "sha256": item.sha256,
            "document_count": len(item.documents),
            "chunk_count": len(item.chunks),
        },
    )
    db.commit()
    return {
        "id": item.id,
        "version_id": item.version_id,
        "sha256": item.sha256,
        "document_count": len(item.documents),
        "chunk_count": len(item.chunks),
        "created_at": item.created_at,
    }


def _tags(value: str) -> list[str]:
    raw = value.strip()
    if not raw:
        return []
    if raw.startswith("["):
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError("标签 JSON 必须是字符串数组")
        values = parsed
    else:
        values = raw.split(",")
    normalized = sorted({str(item).strip() for item in values if str(item).strip()})
    if len(normalized) > 30 or any(len(item) > 50 for item in normalized):
        raise ValueError("最多 30 个标签，每个标签不超过 50 字")
    return normalized


def _decode_plain_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("文本编码无法识别，请转换为 UTF-8")
