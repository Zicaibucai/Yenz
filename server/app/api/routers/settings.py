from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context, require_min_role
from app.config import get_settings
from app.database import get_db
from app.models import ModelProviderRecord, ToolRecord
from app.schemas import ModelProviderCreate, ToolCreate
from app.services.about import build_about_info
from app.services.audit import audit
from app.services.model_provider import (
    PROVIDER_TEMPLATES,
    ProviderError,
    get_workspace_model_provider,
)
from app.services.security import encrypt_secret

router = APIRouter(tags=["模型与工具"])


@router.get("/api/system/about")
def system_about(
    context: RequestContext = Depends(get_context),
) -> Dict[str, Any]:
    del context
    return build_about_info(get_settings())


def _provider_response(record: Optional[ModelProviderRecord], workspace_id: str) -> Dict[str, Any]:
    settings = get_settings()
    return {
        "id": record.id if record else "environment",
        "workspace_id": workspace_id,
        "provider": record.provider if record else settings.resolved_llm_provider,
        "display_name": record.display_name if record else settings.resolved_llm_provider.title(),
        "base_url": record.base_url if record else settings.resolved_llm_base_url,
        "model": record.model if record else settings.resolved_llm_model,
        "fast_model": record.fast_model if record else settings.resolved_llm_fast_model,
        "api_key_masked": "••••••••"
        if (record and record.encrypted_api_key) or settings.resolved_llm_api_key
        else "",
        "mode": record.provider if record else settings.resolved_llm_provider,
        "last_test_success": record.last_test_success if record else None,
        "last_latency_ms": record.last_latency_ms if record else None,
    }


@router.get("/api/model-providers/templates")
def list_provider_templates(
    context: RequestContext = Depends(get_context),
) -> List[Dict[str, Any]]:
    del context
    return PROVIDER_TEMPLATES


@router.get("/api/models")
def list_models(
    context: RequestContext = Depends(get_context), db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    record = db.scalar(
        select(ModelProviderRecord).where(
            ModelProviderRecord.workspace_id == context.workspace_id,
            ModelProviderRecord.deleted_at.is_(None),
        )
    )
    return [_provider_response(record, context.workspace_id)]


@router.post("/api/models")
def configure_model(
    payload: ModelProviderCreate,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    record = db.scalar(
        select(ModelProviderRecord).where(
            ModelProviderRecord.workspace_id == context.workspace_id,
            ModelProviderRecord.deleted_at.is_(None),
        )
    )
    if not record:
        record = ModelProviderRecord(
            workspace_id=context.workspace_id,
            provider=payload.provider,
            display_name=payload.display_name,
            base_url=payload.base_url,
            model=payload.model,
            fast_model=payload.fast_model,
        )
        db.add(record)
    else:
        record.provider = payload.provider
        record.display_name = payload.display_name
        record.base_url = payload.base_url
        record.model = payload.model
        record.fast_model = payload.fast_model
    if payload.api_key:
        record.encrypted_api_key = encrypt_secret(payload.api_key)
    audit(
        db,
        "model_provider.configure",
        "model_provider",
        context.user.id,
        context.workspace_id,
        record.id,
        {"provider": payload.provider, "model": payload.model, "key_changed": bool(payload.api_key)},
    )
    db.commit()
    db.refresh(record)
    return _provider_response(record, context.workspace_id)


@router.post("/api/model-providers/test")
async def test_model_provider(
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    record = db.scalar(
        select(ModelProviderRecord).where(
            ModelProviderRecord.workspace_id == context.workspace_id,
            ModelProviderRecord.deleted_at.is_(None),
        )
    )
    provider = get_workspace_model_provider(db, context.workspace_id)
    try:
        result = await provider.test_connection()
    except ProviderError as exc:
        result = {
            "success": False,
            "provider": record.provider if record else get_settings().resolved_llm_provider,
            "model": record.model if record else get_settings().resolved_llm_model,
            "latency_ms": 0,
            "message": str(exc),
        }
    finally:
        await provider.aclose()
    if record:
        record.last_test_success = bool(result["success"])
        record.last_latency_ms = int(result["latency_ms"])
    audit(
        db,
        "model_provider.test",
        "model_provider",
        context.user.id,
        context.workspace_id,
        record.id if record else None,
        {"success": result["success"], "latency_ms": result["latency_ms"]},
    )
    db.commit()
    return {
        "success": result["success"],
        "provider": result["provider"],
        "model": result["model"],
        "latency_ms": result["latency_ms"],
        "message": result["message"],
    }


@router.post("/api/model-providers/deepseek/test")
async def test_deepseek(
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Backward-compatible alias of /api/model-providers/test."""
    return await test_model_provider(context, db)


@router.get("/api/tools")
def list_tools(
    context: RequestContext = Depends(get_context), db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    tools = db.scalars(
        select(ToolRecord).where(
            ToolRecord.workspace_id == context.workspace_id, ToolRecord.deleted_at.is_(None)
        )
    )
    return [
        {
            "id": tool.id,
            "name": tool.name,
            "tool_type": tool.tool_type,
            "config": tool.config,
            "enabled": tool.enabled,
        }
        for tool in tools
    ]


@router.post("/api/tools")
def create_tool(
    payload: ToolCreate,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    tool = ToolRecord(
        workspace_id=context.workspace_id,
        name=payload.name,
        tool_type=payload.tool_type,
        config=payload.config,
    )
    db.add(tool)
    db.flush()
    audit(
        db,
        "tool.create",
        "tool",
        context.user.id,
        context.workspace_id,
        tool.id,
        {"name": tool.name},
    )
    db.commit()
    return {
        "id": tool.id,
        "name": tool.name,
        "tool_type": tool.tool_type,
        "config": tool.config,
        "enabled": tool.enabled,
    }
