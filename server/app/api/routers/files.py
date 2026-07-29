import hashlib
import uuid
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.config import get_settings
from app.database import get_db
from app.models import FileRecord
from app.services.audit import audit

router = APIRouter(prefix="/api/files", tags=["文件"])
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".txt", ".md", ".pdf"}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_file(
    upload: UploadFile = File(...),
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    original_name = Path(upload.filename or "upload").name
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="仅支持 CSV、XLSX、TXT、Markdown 和 PDF")
    content = await upload.read()
    settings = get_settings()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"文件不能超过 {settings.max_upload_mb}MB")
    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4()}{extension}"
    path = storage / stored_name
    path.write_bytes(content)
    record = FileRecord(
        workspace_id=context.workspace_id,
        uploaded_by=context.user.id,
        original_name=original_name,
        stored_name=stored_name,
        content_type=upload.content_type or "application/octet-stream",
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    db.add(record)
    db.flush()
    audit(
        db,
        "file.upload",
        "file",
        context.user.id,
        context.workspace_id,
        record.id,
        {"name": original_name, "size": len(content)},
    )
    db.commit()
    return {
        "id": record.id,
        "name": original_name,
        "content_type": record.content_type,
        "size_bytes": len(content),
    }


@router.get("/{file_id}")
def download_file(
    file_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> FileResponse:
    record = db.scalar(
        select(FileRecord).where(
            FileRecord.id == file_id,
            FileRecord.workspace_id == context.workspace_id,
            FileRecord.deleted_at.is_(None),
        )
    )
    if not record:
        raise HTTPException(status_code=404, detail="文件不存在")
    path = Path(get_settings().storage_dir) / record.stored_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="文件内容不存在")
    return FileResponse(path, media_type=record.content_type, filename=record.original_name)
