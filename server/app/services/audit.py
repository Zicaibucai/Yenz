from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.services.security import mask_sensitive


def audit(
    db: Session,
    action: str,
    resource_type: str,
    actor_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    resource_id: Optional[str] = None,
    detail: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> None:
    db.add(
        AuditLog(
            action=action,
            resource_type=resource_type,
            actor_id=actor_id,
            workspace_id=workspace_id,
            resource_id=resource_id,
            detail=mask_sensitive(detail or {}),
            ip_address=ip_address,
        )
    )
