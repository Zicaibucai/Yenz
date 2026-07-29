import json
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context
from app.database import get_db
from app.domain.dry_run import DryRunRequest, GovernanceDemoRequest
from app.domain.dsl import ApplicationDSL
from app.models import Application, WorkflowVersion
from app.services.audit import audit
from app.services.dry_run import (
    governance_comparison,
    recent_historical_runs,
    simulate_dry_run,
)

router = APIRouter(prefix="/api/apps", tags=["干跑模拟"])


def _application(
    db: Session, app_id: str, workspace_id: str
) -> Application:
    application = db.scalar(
        select(Application).where(
            Application.id == app_id,
            Application.workspace_id == workspace_id,
            Application.deleted_at.is_(None),
        )
    )
    if not application or not application.current_version_id:
        raise HTTPException(status_code=404, detail="应用或当前版本不存在")
    return application


def _version_and_dsl(
    db: Session, application: Application
) -> tuple[WorkflowVersion, ApplicationDSL]:
    version = db.get(WorkflowVersion, application.current_version_id)
    if not version:
        raise HTTPException(status_code=409, detail="当前版本不存在")
    return version, ApplicationDSL.model_validate(version.dsl)


@router.get("/{app_id}/dry-runs/context")
def dry_run_context(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    version, dsl = _version_and_dsl(db, application)
    return {
        "version_id": version.id,
        "version_number": version.version_number,
        "historical_runs": recent_historical_runs(db, application),
        "deletable_nodes": [
            {
                "id": node.id,
                "name": node.name,
                "type": node.type.value,
            }
            for node in dsl.workflow.nodes
            if node.type.value not in {"START", "END"} and not node.disabled
        ],
    }


@router.post("/{app_id}/dry-runs")
def create_dry_run(
    app_id: str,
    payload: DryRunRequest,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    version, dsl = _version_and_dsl(db, application)
    try:
        result = simulate_dry_run(db, application, version, dsl, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(
        db,
        "dry_run.create",
        "application",
        context.user.id,
        context.workspace_id,
        application.id,
        {
            "simulation_id": result["simulation_id"],
            "version_id": version.id,
            "data_source": payload.data_source,
            "external_calls_executed": False,
            "possible_failure_count": len(result["possible_failures"]),
        },
    )
    db.commit()
    return result


@router.post("/{app_id}/dry-runs/export")
def export_dry_run(
    app_id: str,
    payload: DryRunRequest,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Response:
    application = _application(db, app_id, context.workspace_id)
    version, dsl = _version_and_dsl(db, application)
    try:
        result = simulate_dry_run(db, application, version, dsl, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    content = json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(
        content,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="SIMULATED-dry-run-{result["simulation_id"]}.json"'
            ),
            "X-Yenz-Simulation": "true",
        },
    )


@router.post("/{app_id}/dry-runs/governance-demo")
def create_governance_demo(
    app_id: str,
    payload: GovernanceDemoRequest,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    version, dsl = _version_and_dsl(db, application)
    try:
        result = governance_comparison(
            db,
            application,
            version,
            dsl,
            payload,
            requested_by=context.user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    audit(
        db,
        "dry_run.governance_demo",
        "application",
        context.user.id,
        context.workspace_id,
        application.id,
        {
            "version_id": version.id,
            "operation": result["same_change"]["operation"],
            "node_id": result["same_change"]["node_id"],
            "direct_status": result["direct_change"]["status"],
            "prevented_formal_failure": result["governed_change"][
                "prevented_formal_failure"
            ],
        },
    )
    db.commit()
    return result
