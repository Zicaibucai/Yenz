from dataclasses import dataclass
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, WorkspaceMember
from app.repositories.workspace import has_min_role, membership_for
from app.services.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class RequestContext:
    user: User
    membership: WorkspaceMember

    @property
    def workspace_id(self) -> str:
        return self.membership.workspace_id


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录已失效") from exc
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不可用")
    return user


def get_context(
    user: User = Depends(get_current_user),
    workspace_id: Optional[str] = Header(default=None, alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
) -> RequestContext:
    member = membership_for(db, user.id, workspace_id)
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无工作区访问权限")
    return RequestContext(user=user, membership=member)


def require_min_role(role: str) -> Callable[..., RequestContext]:
    def dependency(context: RequestContext = Depends(get_context)) -> RequestContext:
        if not has_min_role(context.membership, role):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")
        return context

    return dependency
