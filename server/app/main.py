import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, Deque, Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routers import (
    approvals,
    apps,
    auth,
    dashboard,
    deployments,
    dry_runs,
    files,
    knowledge,
    modeling,
    projects,
    public,
    runs,
    settings,
)
from app.config import get_settings
from app.database import SessionLocal
from app.services.approval_timeout import approval_timeout_manager
from app.services.runtime import runtime_manager
from app.services.security import mask_sensitive

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("yenz")
rate_windows: Dict[str, Deque[float]] = defaultdict(deque)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not get_settings().resolved_llm_api_key:
        raise RuntimeError(
            "必须配置 LLM_API_KEY（或旧版 DEEPSEEK_API_KEY）；平台不提供本地模型降级"
        )
    await runtime_manager.start()
    await approval_timeout_manager.start()
    yield
    await approval_timeout_manager.close()
    await runtime_manager.close()


app = FastAPI(
    title="Yenz Studio API",
    version=get_settings().app_version,
    description="以 Application DSL 为唯一事实来源的企业流程版本控制与治理系统",
    lifespan=lifespan,
)
settings_config = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings_config.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_and_rate_limit(request: Request, call_next: Any) -> Any:
    request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
    request.state.request_id = request_id
    key = request.headers.get("X-Workspace-Id") or (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    window = rate_windows[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= settings_config.workspace_rate_limit_per_minute:
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "RATE_LIMITED",
                    "message": "请求过于频繁，请稍后重试",
                    "details": None,
                    "request_id": request_id,
                }
            },
        )
    window.append(now)
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    message = detail if isinstance(detail, str) else detail.get("message", "请求失败")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": f"HTTP_{exc.status_code}",
                "message": message,
                "details": mask_sensitive(detail if not isinstance(detail, str) else None),
                "request_id": getattr(request.state, "request_id", None),
            }
        },
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "请求参数校验失败",
                "details": mask_sensitive(exc.errors()),
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled request error %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "服务暂时不可用",
                "details": None,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


@app.get("/health", tags=["系统"])
def health() -> Dict[str, str]:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "model_provider": get_settings().resolved_llm_provider,
    }


for router in (
    auth.router,
    projects.router,
    modeling.router,
    apps.router,
    deployments.router,
    dry_runs.router,
    knowledge.router,
    runs.router,
    approvals.router,
    files.router,
    settings.router,
    dashboard.router,
    public.router,
):
    app.include_router(router)
