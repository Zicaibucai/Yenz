from collections.abc import Iterable
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import WorkspaceMember

ROLE_LEVEL = {"VIEWER": 1, "EDITOR": 2, "ADMIN": 3}


def membership_for(
    db: Session, user_id: str, workspace_id: Optional[str] = None
) -> Optional[WorkspaceMember]:
    statement = select(WorkspaceMember).where(WorkspaceMember.user_id == user_id)
    if workspace_id:
        statement = statement.where(WorkspaceMember.workspace_id == workspace_id)
    return db.scalar(statement.order_by(WorkspaceMember.created_at.asc()))


def require_role(member: WorkspaceMember, allowed: Iterable[str]) -> bool:
    return member.role in set(allowed)


def has_min_role(member: WorkspaceMember, role: str) -> bool:
    return ROLE_LEVEL.get(member.role, 0) >= ROLE_LEVEL.get(role, 99)
