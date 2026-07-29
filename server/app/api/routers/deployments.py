from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context, require_min_role
from app.database import get_db
from app.models import (
    Application,
    Deployment,
    Environment,
    ModelProviderRecord,
    Run,
    User,
    WorkflowVersion,
    utcnow,
)
from app.schemas import (
    DeploymentApproval,
    DeploymentRequest,
    EnvironmentUpdate,
    PromotionRequest,
    RollbackRequest,
)
from app.services.audit import audit
from app.services.deployment_service import (
    activate_deployment,
    ensure_default_environments,
    latest_active_deployment,
    request_deployment,
)
from app.services.impact_analysis import analyze_impact
from app.services.knowledge import create_knowledge_snapshot

router = APIRouter(prefix="/api/apps", tags=["环境发布"])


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


def _environment(
    db: Session, application: Application, environment_id: str
) -> Environment:
    item = db.scalar(
        select(Environment).where(
            Environment.id == environment_id,
            Environment.application_id == application.id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="环境不存在")
    return item


def _version(
    db: Session, application: Application, version_id: str
) -> WorkflowVersion:
    item = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.id == version_id,
            WorkflowVersion.application_id == application.id,
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="版本不存在")
    return item


def _deployment_payload(db: Session, item: Deployment) -> Dict[str, Any]:
    version = db.get(WorkflowVersion, item.version_id)
    requester = db.get(User, item.requested_by)
    approver = db.get(User, item.approved_by) if item.approved_by else None
    return {
        "id": item.id,
        "environment_id": item.environment_id,
        "version_id": item.version_id,
        "version_number": version.version_number if version else None,
        "requested_by": item.requested_by,
        "requester_name": requester.name if requester else "未知用户",
        "approved_by": item.approved_by,
        "approver_name": approver.name if approver else None,
        "approval_status": item.approval_status,
        "status": item.status,
        "action": item.action,
        "access_type": item.access_type,
        "source_deployment_id": item.source_deployment_id,
        "knowledge_snapshot_id": item.knowledge_snapshot_id,
        "created_at": item.created_at,
        "approved_at": item.approved_at,
        "deployed_at": item.deployed_at,
    }


def _environment_payload(db: Session, item: Environment) -> Dict[str, Any]:
    current = db.get(WorkflowVersion, item.current_version_id) if item.current_version_id else None
    active = latest_active_deployment(db, item.id)
    publisher = db.get(User, active.requested_by) if active else None
    history = list(
        db.scalars(
            select(Deployment)
            .where(Deployment.environment_id == item.id)
            .order_by(Deployment.created_at.desc())
            .limit(30)
        )
    )
    return {
        "id": item.id,
        "application_id": item.application_id,
        "name": item.name,
        "display_name": item.display_name,
        "slug": item.slug,
        "status": item.status,
        "access_type": item.access_type,
        "model_provider_mode": item.model_provider_mode,
        "model_provider_id": item.model_provider_id,
        "variables": item.variables or {},
        "current_version_id": item.current_version_id,
        "current_version_number": current.version_number if current else None,
        "publisher_name": publisher.name if publisher else None,
        "published_at": active.deployed_at if active else None,
        "url": f"/published/{item.slug}",
        "api_url": f"/api/public/apps/{item.slug}/runs",
        "deployments": [_deployment_payload(db, row) for row in history],
    }


def _impact(
    db: Session,
    application: Application,
    environment: Environment,
    target: WorkflowVersion,
) -> Dict[str, Any]:
    previous = (
        db.get(WorkflowVersion, environment.current_version_id)
        if environment.current_version_id
        else None
    )
    empty = {
        "workflow": {"nodes": [], "edges": [], "entry": "", "exits": []},
        "variables": [],
        "tests": [],
        "page_schema": {"components": []},
    }
    running = list(
        db.scalars(
            select(Run).where(
                Run.application_id == application.id,
                Run.environment_id == environment.id,
                Run.status.in_(["PENDING", "RUNNING", "WAITING_APPROVAL"]),
                Run.version_id != target.id,
            )
        )
    )
    return {
        "environment": {
            "id": environment.id,
            "name": environment.name,
            "display_name": environment.display_name,
        },
        "from_version_id": previous.id if previous else None,
        "from_version_number": previous.version_number if previous else None,
        "to_version_id": target.id,
        "to_version_number": target.version_number,
        "running_old_instances": {
            "count": len(running),
            "message": (
                f"当前有 {len(running)} 个运行中实例绑定旧版本，将继续按旧版本执行完毕"
            ),
        },
        "impact_report": analyze_impact(
            previous.dsl if previous else empty,
            target.dsl,
            environments=[
                {
                    "id": environment.id,
                    "name": environment.display_name,
                    "version_id": environment.current_version_id,
                    "access_type": environment.access_type,
                }
            ],
        ),
    }


@router.get("/{app_id}/environments")
def list_environments(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    application = _application(db, app_id, context.workspace_id)
    items = ensure_default_environments(db, application, context.user.id)
    db.commit()
    return [_environment_payload(db, item) for item in items]


@router.patch("/{app_id}/environments/{environment_id}")
def update_environment(
    app_id: str,
    environment_id: str,
    payload: EnvironmentUpdate,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    environment = _environment(db, application, environment_id)
    values = payload.model_dump(exclude_unset=True)
    if "model_provider_id" in values and values["model_provider_id"]:
        record = db.get(ModelProviderRecord, values["model_provider_id"])
        if not record or record.workspace_id != context.workspace_id:
            raise HTTPException(status_code=422, detail="模型提供方不属于当前工作区")
    prospective_mode = values.get(
        "model_provider_mode", environment.model_provider_mode
    )
    prospective_provider_id = (
        values["model_provider_id"]
        if "model_provider_id" in values
        else environment.model_provider_id
    )
    if prospective_mode == "CUSTOM" and not prospective_provider_id:
        raise HTTPException(status_code=422, detail="CUSTOM 模式必须指定模型提供方")
    if values.get("variables") is None and "variables" in values:
        values["variables"] = {}
    for key, value in values.items():
        setattr(environment, key, value)
    audit(
        db,
        "environment.configure",
        "environment",
        context.user.id,
        context.workspace_id,
        environment.id,
        {"fields": sorted(values)},
    )
    db.commit()
    return _environment_payload(db, environment)


@router.get("/{app_id}/environments/{environment_id}/publish/impact")
def deployment_impact(
    app_id: str,
    environment_id: str,
    version_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    environment = _environment(db, application, environment_id)
    return _impact(db, application, environment, _version(db, application, version_id))


@router.post("/{app_id}/environments/{environment_id}/deploy")
def deploy(
    app_id: str,
    environment_id: str,
    payload: DeploymentRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    environment = _environment(db, application, environment_id)
    version_id = payload.version_id or application.current_version_id
    if not version_id:
        raise HTTPException(status_code=409, detail="应用尚无可发布版本")
    version = _version(db, application, version_id)
    impact = _impact(db, application, environment, version)
    snapshot = (
        create_knowledge_snapshot(
            db, application.id, version.id, context.user.id
        )
        if payload.freeze_knowledge
        else None
    )
    try:
        deployment = request_deployment(
            db,
            application,
            environment,
            version,
            context.user.id,
            context.workspace_id,
            access_type=payload.access_type,
            knowledge_snapshot_id=snapshot.id if snapshot else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return {
        "deployment": _deployment_payload(db, deployment),
        "environment": _environment_payload(db, environment),
        "impact_report": impact["impact_report"],
        "running_old_instances": impact["running_old_instances"],
    }


@router.post("/{app_id}/deployments/{deployment_id}/approve")
def approve_deployment(
    app_id: str,
    deployment_id: str,
    payload: DeploymentApproval,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    deployment = db.scalar(
        select(Deployment).where(
            Deployment.id == deployment_id,
            Deployment.application_id == application.id,
        )
    )
    if not deployment:
        raise HTTPException(status_code=404, detail="部署申请不存在")
    if deployment.status != "PENDING_APPROVAL":
        raise HTTPException(status_code=409, detail="部署申请已处理")
    environment = _environment(db, application, deployment.environment_id)
    activate_deployment(
        db, application, environment, deployment, context.user.id, context.workspace_id
    )
    audit(
        db,
        "deployment.approve",
        "deployment",
        context.user.id,
        context.workspace_id,
        deployment.id,
        {"comment": payload.comment},
    )
    db.commit()
    return {
        "deployment": _deployment_payload(db, deployment),
        "environment": _environment_payload(db, environment),
    }


@router.post("/{app_id}/deployments/{deployment_id}/reject")
def reject_deployment(
    app_id: str,
    deployment_id: str,
    payload: DeploymentApproval,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    deployment = db.scalar(
        select(Deployment).where(
            Deployment.id == deployment_id,
            Deployment.application_id == application.id,
        )
    )
    if not deployment:
        raise HTTPException(status_code=404, detail="部署申请不存在")
    if deployment.status != "PENDING_APPROVAL":
        raise HTTPException(status_code=409, detail="部署申请已处理")
    deployment.status = "REJECTED"
    deployment.approval_status = "REJECTED"
    deployment.approved_by = context.user.id
    deployment.approved_at = utcnow()
    audit(
        db,
        "deployment.reject",
        "deployment",
        context.user.id,
        context.workspace_id,
        deployment.id,
        {"comment": payload.comment},
    )
    db.commit()
    return _deployment_payload(db, deployment)


@router.post("/{app_id}/environments/{environment_id}/promote")
def promote(
    app_id: str,
    environment_id: str,
    payload: PromotionRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    target = _environment(db, application, environment_id)
    source = _environment(db, application, payload.source_environment_id)
    if source.name != "staging" or target.name != "prod":
        raise HTTPException(status_code=422, detail="仅支持 staging 提升到 prod")
    if not source.current_version_id:
        raise HTTPException(status_code=409, detail="staging 尚未发布版本")
    source_deployment = latest_active_deployment(db, source.id)
    version = _version(db, application, source.current_version_id)
    snapshot_id = None
    if payload.freeze_knowledge:
        if source_deployment and source_deployment.knowledge_snapshot_id:
            snapshot_id = source_deployment.knowledge_snapshot_id
        else:
            snapshot_id = create_knowledge_snapshot(
                db, application.id, version.id, context.user.id
            ).id
    deployment = request_deployment(
        db,
        application,
        target,
        version,
        context.user.id,
        context.workspace_id,
        action="PROMOTE",
        access_type=payload.access_type,
        source_deployment_id=source_deployment.id if source_deployment else None,
        knowledge_snapshot_id=snapshot_id,
    )
    db.commit()
    return {
        "deployment": _deployment_payload(db, deployment),
        "environment": _environment_payload(db, target),
        "impact": _impact(db, application, target, version),
    }


@router.post("/{app_id}/environments/{environment_id}/rollback")
def rollback(
    app_id: str,
    environment_id: str,
    payload: RollbackRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    environment = _environment(db, application, environment_id)
    version = _version(db, application, payload.version_id)
    historical = db.scalar(
        select(Deployment).where(
            Deployment.environment_id == environment.id,
            Deployment.version_id == version.id,
            Deployment.status.in_(["ACTIVE", "SUPERSEDED"]),
        )
    )
    if not historical:
        raise HTTPException(status_code=422, detail="只能回滚到该环境曾生效的历史版本")
    deployment = request_deployment(
        db,
        application,
        environment,
        version,
        context.user.id,
        context.workspace_id,
        action="ROLLBACK",
        access_type=payload.access_type,
        knowledge_snapshot_id=(
            historical.knowledge_snapshot_id
            if payload.freeze_knowledge and historical.knowledge_snapshot_id
            else create_knowledge_snapshot(
                db, application.id, version.id, context.user.id
            ).id
            if payload.freeze_knowledge
            else None
        ),
    )
    db.commit()
    return {
        "deployment": _deployment_payload(db, deployment),
        "environment": _environment_payload(db, environment),
        "impact": _impact(db, application, environment, version),
    }
