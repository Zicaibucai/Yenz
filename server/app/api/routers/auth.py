from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.database import get_db
from app.models import User
from app.repositories.workspace import membership_for
from app.schemas import LoginRequest, LoginResponse, UserResponse
from app.services.audit import audit
from app.services.security import create_access_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["认证"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        audit(
            db,
            "auth.login_failed",
            "user",
            detail={"email": payload.email},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码错误")
    member = membership_for(db, user.id)
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="用户未加入工作区")
    audit(
        db,
        "auth.login",
        "user",
        actor_id=user.id,
        workspace_id=member.workspace_id,
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return LoginResponse(
        access_token=create_access_token(user.id),
        user=UserResponse.model_validate(user),
        workspace_id=member.workspace_id,
    )


@router.get("/me")
def me(context: RequestContext = Depends(get_context)) -> Dict[str, Any]:
    return {
        "user": UserResponse.model_validate(context.user),
        "workspace_id": context.workspace_id,
        "role": context.membership.role,
        "model_provider": "deepseek",
    }
