import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Application,
    Deployment,
    Environment,
    WorkflowVersion,
    utcnow,
)
from app.services.audit import audit

ENVIRONMENT_DEFINITIONS = (
    ("dev", "开发环境", "WORKSPACE"),
    ("staging", "预发布环境", "WORKSPACE"),
    ("prod", "生产环境", "WORKSPACE"),
)


def _slug_base(application: Application) -> str:
    return (
        re.sub(r"[^a-z0-9-]+", "-", application.name.lower()).strip("-")
        or f"app-{application.id[:8]}"
    )


def _unique_environment_slug(db: Session, application: Application, environment_name: str) -> str:
    base = f"{_slug_base(application)[:120]}-{application.id[:6]}-{environment_name}"
    slug = base
    suffix = 1
    while db.scalar(select(Environment.id).where(Environment.slug == slug)):
        suffix += 1
        slug = f"{base}-{suffix}"
    return slug


def ensure_default_environments(
    db: Session, application: Application, user_id: str
) -> list[Environment]:
    existing = {
        item.name: item
        for item in db.scalars(
            select(Environment).where(Environment.application_id == application.id)
        )
    }
    for name, display_name, provider_mode in ENVIRONMENT_DEFINITIONS:
        if name in existing:
            continue
        item = Environment(
            application_id=application.id,
            name=name,
            display_name=display_name,
            slug=_unique_environment_slug(db, application, name),
            status="ACTIVE",
            access_type="INTERNAL",
            model_provider_mode=provider_mode,
            variables={},
            created_by=user_id,
        )
        db.add(item)
        db.flush()
        existing[name] = item
    return [existing[name] for name, _, _ in ENVIRONMENT_DEFINITIONS]


def activate_deployment(
    db: Session,
    application: Application,
    environment: Environment,
    deployment: Deployment,
    actor_id: str,
    workspace_id: str,
) -> Deployment:
    active = list(
        db.scalars(
            select(Deployment).where(
                Deployment.environment_id == environment.id,
                Deployment.status == "ACTIVE",
                Deployment.id != deployment.id,
            )
        )
    )
    for previous in active:
        previous.status = "SUPERSEDED"
    now = utcnow()
    deployment.status = "ACTIVE"
    deployment.approval_status = "NOT_REQUIRED" if environment.name == "dev" else "APPROVED"
    deployment.approved_by = actor_id if environment.name != "dev" else None
    deployment.approved_at = now if environment.name != "dev" else None
    deployment.deployed_at = now
    environment.current_version_id = deployment.version_id
    environment.access_type = deployment.access_type
    version = db.get(WorkflowVersion, deployment.version_id)
    if version:
        version.is_published = True
    application.status = "PUBLISHED"
    audit(
        db,
        f"deployment.{deployment.action.lower()}.activate",
        "deployment",
        actor_id,
        workspace_id,
        deployment.id,
        {
            "application_id": application.id,
            "environment_id": environment.id,
            "environment": environment.name,
            "version_id": deployment.version_id,
            "access_type": deployment.access_type,
        },
    )
    return deployment


def request_deployment(
    db: Session,
    application: Application,
    environment: Environment,
    version: WorkflowVersion,
    actor_id: str,
    workspace_id: str,
    *,
    action: str = "DEPLOY",
    access_type: Optional[str] = None,
    source_deployment_id: Optional[str] = None,
    knowledge_snapshot_id: Optional[str] = None,
) -> Deployment:
    if version.application_id != application.id:
        raise ValueError("版本不属于当前应用")
    if environment.application_id != application.id:
        raise ValueError("环境不属于当前应用")
    normalized_access = (access_type or environment.access_type).upper()
    if normalized_access not in {"INTERNAL", "PUBLIC"}:
        raise ValueError("访问方式必须是 INTERNAL 或 PUBLIC")
    approval_required = environment.name in {"staging", "prod"}
    deployment = Deployment(
        application_id=application.id,
        environment_id=environment.id,
        version_id=version.id,
        requested_by=actor_id,
        approval_status="PENDING" if approval_required else "NOT_REQUIRED",
        status="PENDING_APPROVAL" if approval_required else "ACTIVE",
        action=action,
        source_deployment_id=source_deployment_id,
        knowledge_snapshot_id=knowledge_snapshot_id,
        access_type=normalized_access,
    )
    db.add(deployment)
    db.flush()
    audit(
        db,
        f"deployment.{action.lower()}.request",
        "deployment",
        actor_id,
        workspace_id,
        deployment.id,
        {
            "application_id": application.id,
            "environment_id": environment.id,
            "environment": environment.name,
            "version_id": version.id,
            "approval_required": approval_required,
        },
    )
    if not approval_required:
        activate_deployment(db, application, environment, deployment, actor_id, workspace_id)
    return deployment


def latest_active_deployment(db: Session, environment_id: str) -> Optional[Deployment]:
    return db.scalar(
        select(Deployment)
        .where(
            Deployment.environment_id == environment_id,
            Deployment.status == "ACTIVE",
        )
        .order_by(Deployment.deployed_at.desc(), Deployment.created_at.desc())
    )
