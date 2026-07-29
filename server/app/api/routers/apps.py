import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context, require_min_role
from app.database import get_db
from app.domain.dsl import ApplicationDSL
from app.domain.patches import VibeApplyRequest, VibePlanRequest
from app.models import (
    Application,
    Branch,
    Deployment,
    Environment,
    Project,
    PublishedApp,
    Run,
    WorkflowVersion,
    utcnow,
)
from app.schemas import AppCreate, AppResponse, AppUpdate, BranchCreate, MergeRequest
from app.services.audit import audit
from app.services.deployment_service import (
    ensure_default_environments,
    request_deployment,
)
from app.services.dsl_diff import normalized_json, structured_diff
from app.services.dsl_merge import three_way_merge
from app.services.dsl_service import (
    apply_patch,
    dsl_json_schema,
    parse_and_validate,
    validate_semantics,
)
from app.services.impact_analysis import analyze_impact
from app.services.model_provider import get_workspace_model_provider
from app.services.templates import template_dsl
from app.services.version_control import (
    common_ancestor,
    create_branch,
    create_version,
    current_branch,
    initialize_application_version,
    switch_branch,
    version_parent_ids,
)
from app.services.vibe import plan_vibe_change

router = APIRouter(prefix="/api/apps", tags=["应用"])


def _application(db: Session, app_id: str, workspace_id: str) -> Application:
    application = db.scalar(
        select(Application).where(
            Application.id == app_id,
            Application.workspace_id == workspace_id,
            Application.deleted_at.is_(None),
        )
    )
    if not application:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="应用不存在")
    return application


def _current_version(db: Session, application: Application) -> WorkflowVersion:
    if not application.current_version_id:
        raise HTTPException(status_code=409, detail="应用尚无工作流版本")
    version = db.get(WorkflowVersion, application.current_version_id)
    if not version:
        raise HTTPException(status_code=409, detail="当前版本不存在")
    return version


def _branch(db: Session, application: Application, branch_id: str) -> Branch:
    branch = db.scalar(
        select(Branch).where(
            Branch.id == branch_id,
            Branch.application_id == application.id,
            Branch.status == "ACTIVE",
        )
    )
    if not branch:
        raise HTTPException(status_code=404, detail="分支不存在")
    return branch


def _published_bindings(db: Session, application: Application) -> List[Dict[str, Any]]:
    environments = list(
        db.scalars(
            select(Environment).where(
                Environment.application_id == application.id,
                Environment.status == "ACTIVE",
                Environment.current_version_id.is_not(None),
            )
        )
    )
    if environments:
        return [
            {
                "id": item.id,
                "name": item.display_name,
                "version_id": item.current_version_id,
                "access_type": item.access_type,
            }
            for item in environments
        ]
    published = list(
        db.scalars(
            select(PublishedApp).where(
                PublishedApp.application_id == application.id,
                PublishedApp.is_active.is_(True),
                PublishedApp.deleted_at.is_(None),
            )
        )
    )
    return [
        {
            "id": item.id,
            "name": f"当前发布（{item.access_type}）",
            "version_id": item.version_id,
            "access_type": item.access_type,
        }
        for item in published
    ]


def _publish_impact_payload(db: Session, application: Application) -> Dict[str, Any]:
    target = _current_version(db, application)
    published = db.scalar(
        select(PublishedApp).where(
            PublishedApp.application_id == application.id,
            PublishedApp.is_active.is_(True),
            PublishedApp.deleted_at.is_(None),
        )
    )
    previous = db.get(WorkflowVersion, published.version_id) if published else None
    before = (
        previous.dsl
        if previous
        else {
            "workflow": {"nodes": [], "edges": [], "entry": "", "exits": []},
            "variables": [],
            "tests": [],
            "page_schema": {"components": []},
        }
    )
    bindings = _published_bindings(db, application) or [
        {
            "id": None,
            "name": "当前发布",
            "version_id": None,
            "access_type": None,
        }
    ]
    running_old = list(
        db.scalars(
            select(Run).where(
                Run.application_id == application.id,
                Run.status.in_(["PENDING", "RUNNING", "WAITING_APPROVAL"]),
                Run.version_id != target.id,
            )
        )
    )
    old_version_numbers = sorted(
        {
            version.version_number
            for run in running_old
            if (version := db.get(WorkflowVersion, run.version_id))
        }
    )
    return {
        "from_version_id": previous.id if previous else None,
        "from_version_number": previous.version_number if previous else None,
        "to_version_id": target.id,
        "to_version_number": target.version_number,
        "running_old_instances": {
            "count": len(running_old),
            "version_numbers": old_version_numbers,
            "message": (
                f"当前有 {len(running_old)} 个运行中实例绑定旧版本，将继续按旧版本执行完毕"
            ),
        },
        "impact_report": analyze_impact(
            before,
            target.dsl,
            environments=bindings,
        ),
    }


def _create_version(
    db: Session,
    application: Application,
    dsl: ApplicationDSL,
    user_id: str,
    summary: str,
) -> WorkflowVersion:
    try:
        return create_version(db, application, dsl, user_id, summary)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("", response_model=List[AppResponse])
def list_apps(
    context: RequestContext = Depends(get_context), db: Session = Depends(get_db)
) -> List[Application]:
    return list(
        db.scalars(
            select(Application)
            .where(
                Application.workspace_id == context.workspace_id, Application.deleted_at.is_(None)
            )
            .order_by(Application.updated_at.desc())
        )
    )


@router.post("", response_model=AppResponse, status_code=status.HTTP_201_CREATED)
def create_app(
    payload: AppCreate,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Application:
    project = db.scalar(
        select(Project).where(
            Project.id == payload.project_id,
            Project.workspace_id == context.workspace_id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    template = payload.template
    if not template and payload.prompt:
        normalized_prompt = payload.prompt.lower()
        if any(keyword in normalized_prompt for keyword in ("数据", "csv", "xlsx", "质量")):
            template = "data-quality"
        elif any(keyword in normalized_prompt for keyword in ("周报", "报告")):
            template = "weekly-report"
        elif any(keyword in normalized_prompt for keyword in ("制度", "知识", "问答")):
            template = "knowledge-qa"
        elif any(keyword in normalized_prompt for keyword in ("审查", "审批", "流程")):
            template = "document-approval"
    raw_dsl = template_dsl(template, payload.name, payload.description)
    dsl, result = parse_and_validate(raw_dsl)
    if not dsl or not result.valid:
        raise HTTPException(
            status_code=422, detail={"message": "模板 DSL 无效", "errors": result.errors}
        )
    application = Application(
        workspace_id=context.workspace_id,
        project_id=project.id,
        name=payload.name,
        description=payload.description or dsl.application.description,
        app_type=dsl.application.app_type,
        created_by=context.user.id,
    )
    db.add(application)
    db.flush()
    initialize_application_version(db, application, dsl, context.user.id, "创建应用")
    ensure_default_environments(db, application, context.user.id)
    audit(
        db,
        "application.create",
        "application",
        context.user.id,
        context.workspace_id,
        application.id,
        {"template": payload.template or "blank"},
    )
    db.commit()
    db.refresh(application)
    return application


@router.get("/dsl/schema")
def get_dsl_schema(context: RequestContext = Depends(get_context)) -> Dict[str, Any]:
    return dsl_json_schema()


@router.get("/{app_id}", response_model=AppResponse)
def get_app(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Application:
    return _application(db, app_id, context.workspace_id)


@router.patch("/{app_id}", response_model=AppResponse)
def update_app(
    app_id: str,
    payload: AppUpdate,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Application:
    application = _application(db, app_id, context.workspace_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(application, key, value)
    audit(db, "application.update", "application", context.user.id, context.workspace_id, app_id)
    db.commit()
    db.refresh(application)
    return application


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_app(
    app_id: str,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> None:
    application = _application(db, app_id, context.workspace_id)
    application.deleted_at = utcnow()
    audit(db, "application.delete", "application", context.user.id, context.workspace_id, app_id)
    db.commit()


@router.get("/{app_id}/dsl")
def get_dsl(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    return _current_version(db, application).dsl


@router.get("/{app_id}/dsl/export")
def export_dsl(
    app_id: str,
    version_id: Optional[str] = None,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Response:
    application = _application(db, app_id, context.workspace_id)
    version = (
        db.scalar(
            select(WorkflowVersion).where(
                WorkflowVersion.id == version_id,
                WorkflowVersion.application_id == application.id,
            )
        )
        if version_id
        else _current_version(db, application)
    )
    if not version:
        raise HTTPException(status_code=404, detail="版本不存在")
    filename = f"yenz-{application.id[:8]}-v{version.version_number}.json"
    return Response(
        normalized_json(version.dsl),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.put("/{app_id}/dsl")
def save_dsl(
    app_id: str,
    payload: Dict[str, Any],
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    dsl, result = parse_and_validate(payload)
    if not dsl or not result.valid:
        raise HTTPException(status_code=422, detail={"message": "DSL 校验失败", **result.as_dict()})
    version = _create_version(
        db, application, dsl, context.user.id, dsl.metadata.change_summary or "保存画布"
    )
    audit(
        db,
        "workflow.save",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        version.id,
        {"version": version.version_number},
    )
    db.commit()
    return {"version_id": version.id, "version_number": version.version_number, "dsl": version.dsl}


@router.post("/{app_id}/dsl/import")
def import_dsl(
    app_id: str,
    payload: Dict[str, Any],
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    dsl, result = parse_and_validate(payload)
    if not dsl or not result.valid:
        raise HTTPException(
            status_code=422,
            detail={"message": "导入 DSL 校验失败", **result.as_dict()},
        )
    version = _create_version(
        db,
        application,
        dsl,
        context.user.id,
        dsl.metadata.change_summary or "导入 DSL",
    )
    audit(
        db,
        "workflow.import",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        version.id,
        {"version": version.version_number},
    )
    db.commit()
    return {
        "version_id": version.id,
        "version_number": version.version_number,
        "dsl": version.dsl,
    }


@router.post("/{app_id}/validate")
def validate_dsl(
    app_id: str,
    payload: Optional[Dict[str, Any]] = None,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    raw = payload or _current_version(db, application).dsl
    _, result = parse_and_validate(raw)
    return result.as_dict()


@router.post("/{app_id}/vibe/plan")
async def plan_vibe(
    app_id: str,
    payload: VibePlanRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    dsl = ApplicationDSL.model_validate(_current_version(db, application).dsl)
    provider = get_workspace_model_provider(db, context.workspace_id)
    try:
        patch = await plan_vibe_change(dsl, payload.instruction, provider)
        preview = apply_patch(dsl, patch)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await provider.aclose()
    result = validate_semantics(preview)
    risks = list(patch.warnings)
    for operation in patch.operations:
        if operation.node and operation.node.type.value in {"HTTP_REQUEST", "SUBWORKFLOW"}:
            risks.append("新增节点可能产生外部调用，发布前需要管理员复核")
    return {
        "understanding": patch.summary,
        "patch": patch.model_dump(mode="json"),
        "risks": risks,
        "validation": result.as_dict(),
        "impact_report": analyze_impact(
            dsl,
            preview,
            patch=patch,
            environments=_published_bindings(db, application),
        ),
        "preview_dsl": preview.model_dump(mode="json"),
    }


@router.post("/{app_id}/vibe/apply")
def apply_vibe(
    app_id: str,
    payload: VibeApplyRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    current = ApplicationDSL.model_validate(_current_version(db, application).dsl)
    try:
        candidate = apply_patch(current, payload.patch)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    version = _create_version(db, application, candidate, context.user.id, payload.patch.summary)
    audit(
        db,
        "vibe.apply",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        version.id,
        {"summary": payload.patch.summary, "instruction": payload.instruction[:300]},
    )
    db.commit()
    return {"version_id": version.id, "version_number": version.version_number, "dsl": version.dsl}


@router.get("/{app_id}/versions")
def list_versions(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    application = _application(db, app_id, context.workspace_id)
    try:
        current_branch(db, application, context.user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    branches = {
        item.id: item
        for item in db.scalars(select(Branch).where(Branch.application_id == application.id))
    }
    versions = list(
        db.scalars(
            select(WorkflowVersion)
            .where(WorkflowVersion.application_id == application.id)
            .order_by(WorkflowVersion.version_number.desc())
        )
    )
    return [
        {
            "id": version.id,
            "branch_id": version.branch_id,
            "branch_name": (
                branches[version.branch_id].name
                if version.branch_id and version.branch_id in branches
                else None
            ),
            "version_number": version.version_number,
            "change_summary": version.change_summary,
            "created_by": version.created_by,
            "created_at": version.created_at,
            "is_published": version.is_published,
            "is_current": version.id == application.current_version_id,
            "is_branch_head": bool(
                version.branch_id
                and version.branch_id in branches
                and branches[version.branch_id].head_version_id == version.id
            ),
            "parent_version_ids": version_parent_ids(db, version.id),
            "dsl": version.dsl,
        }
        for version in versions
    ]


@router.get("/{app_id}/versions/diff")
def diff_versions(
    app_id: str,
    from_version_id: str,
    to_version_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    versions = list(
        db.scalars(
            select(WorkflowVersion).where(
                WorkflowVersion.application_id == application.id,
                WorkflowVersion.id.in_([from_version_id, to_version_id]),
            )
        )
    )
    by_id = {item.id: item for item in versions}
    if from_version_id not in by_id or to_version_id not in by_id:
        raise HTTPException(status_code=404, detail="对比版本不存在")
    return {
        "from_version_id": from_version_id,
        "to_version_id": to_version_id,
        "diff": structured_diff(by_id[from_version_id].dsl, by_id[to_version_id].dsl),
    }


@router.get("/{app_id}/branches")
def list_branches(
    app_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    application = _application(db, app_id, context.workspace_id)
    try:
        current = current_branch(db, application, context.user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    items = list(
        db.scalars(
            select(Branch)
            .where(Branch.application_id == application.id)
            .order_by(Branch.name.asc())
        )
    )
    return [
        {
            "id": item.id,
            "application_id": item.application_id,
            "name": item.name,
            "base_version_id": item.base_version_id,
            "head_version_id": item.head_version_id,
            "head_version_number": (
                db.get(WorkflowVersion, item.head_version_id).version_number
                if item.head_version_id and db.get(WorkflowVersion, item.head_version_id)
                else None
            ),
            "status": item.status,
            "created_by": item.created_by,
            "created_at": item.created_at,
            "is_current": item.id == current.id,
        }
        for item in items
    ]


@router.post("/{app_id}/branches", status_code=status.HTTP_201_CREATED)
def create_workflow_branch(
    app_id: str,
    payload: BranchCreate,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    from_version = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.id == payload.from_version_id,
            WorkflowVersion.application_id == application.id,
        )
    )
    if not from_version:
        raise HTTPException(status_code=404, detail="基版本不存在")
    try:
        branch = create_branch(db, application, payload.name, from_version, context.user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        db,
        "workflow.branch.create",
        "branch",
        context.user.id,
        context.workspace_id,
        branch.id,
        {"name": branch.name, "from_version_id": from_version.id},
    )
    db.commit()
    return {
        "id": branch.id,
        "name": branch.name,
        "base_version_id": branch.base_version_id,
        "head_version_id": branch.head_version_id,
        "status": branch.status,
        "is_current": False,
    }


@router.post("/{app_id}/branches/{branch_id}/switch")
def switch_workflow_branch(
    app_id: str,
    branch_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    branch = _branch(db, application, branch_id)
    try:
        switch_branch(db, application, branch)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    audit(
        db,
        "workflow.branch.switch",
        "branch",
        context.user.id,
        context.workspace_id,
        branch.id,
        {"name": branch.name, "head_version_id": branch.head_version_id},
    )
    db.commit()
    return {
        "branch_id": branch.id,
        "branch_name": branch.name,
        "version_id": branch.head_version_id,
    }


def _merge_preview(
    db: Session,
    application: Application,
    payload: MergeRequest,
) -> Dict[str, Any]:
    source = _branch(db, application, payload.source_branch_id)
    target = _branch(db, application, payload.target_branch_id)
    if source.id == target.id:
        raise HTTPException(status_code=409, detail="不能合并同一个分支")
    if not source.head_version_id or not target.head_version_id:
        raise HTTPException(status_code=409, detail="待合并分支没有头版本")
    source_head = db.get(WorkflowVersion, source.head_version_id)
    target_head = db.get(WorkflowVersion, target.head_version_id)
    if not source_head or not target_head:
        raise HTTPException(status_code=409, detail="分支头版本不存在")
    base = common_ancestor(db, target_head.id, source_head.id)
    if not base:
        raise HTTPException(status_code=409, detail="两个分支没有共同祖先")
    merged = three_way_merge(
        base.dsl,
        target_head.dsl,
        source_head.dsl,
        [item.model_dump(mode="json") for item in payload.resolutions],
    )
    merged["impact_report"] = analyze_impact(
        target_head.dsl,
        merged["merged_dsl"],
        environments=_published_bindings(db, application),
    )
    return {
        "source_branch": {"id": source.id, "name": source.name},
        "target_branch": {"id": target.id, "name": target.name},
        "base_version": {"id": base.id, "version_number": base.version_number},
        "source_head": {
            "id": source_head.id,
            "version_number": source_head.version_number,
        },
        "target_head": {
            "id": target_head.id,
            "version_number": target_head.version_number,
        },
        "source_diff": structured_diff(base.dsl, source_head.dsl),
        "target_diff": structured_diff(base.dsl, target_head.dsl),
        **merged,
    }


@router.get("/{app_id}/publish/impact")
def publish_impact(
    app_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    return _publish_impact_payload(db, application)


@router.post("/{app_id}/merge/preview")
def preview_branch_merge(
    app_id: str,
    payload: MergeRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    return _merge_preview(db, application, payload)


@router.post("/{app_id}/merge")
def merge_branches(
    app_id: str,
    payload: MergeRequest,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    preview = _merge_preview(db, application, payload)
    unresolved = [item for item in preview["text_conflicts"] if not item.get("resolved", False)]
    if unresolved:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "仍有未解决的字段冲突",
                "conflicts": unresolved,
            },
        )
    if preview["semantic_conflicts"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "合并结果存在语义冲突",
                "conflicts": preview["semantic_conflicts"],
            },
        )
    dsl, validation = parse_and_validate(preview["merged_dsl"])
    if not dsl or not validation.valid:
        raise HTTPException(
            status_code=422,
            detail={"message": "合并结果校验失败", **validation.as_dict()},
        )
    target = _branch(db, application, payload.target_branch_id)
    source = _branch(db, application, payload.source_branch_id)
    version = create_version(
        db,
        application,
        dsl,
        context.user.id,
        payload.summary or f"合并 {source.name} 到 {target.name}",
        branch=target,
        additional_parent_ids=[preview["source_head"]["id"]],
    )
    audit(
        db,
        "workflow.merge",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        version.id,
        {
            "source_branch_id": source.id,
            "target_branch_id": target.id,
            "base_version_id": preview["base_version"]["id"],
            "parent_version_ids": version_parent_ids(db, version.id),
        },
    )
    db.commit()
    return {
        "version_id": version.id,
        "version_number": version.version_number,
        "branch_id": target.id,
        "parent_version_ids": version_parent_ids(db, version.id),
        "dsl": version.dsl,
    }


@router.post("/{app_id}/versions/{version_id}/restore")
def restore_version(
    app_id: str,
    version_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    historical = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.id == version_id,
            WorkflowVersion.application_id == application.id,
        )
    )
    if not historical:
        raise HTTPException(status_code=404, detail="历史版本不存在")
    dsl = ApplicationDSL.model_validate(historical.dsl)
    restored = _create_version(
        db, application, dsl, context.user.id, f"恢复自 v{historical.version_number}"
    )
    audit(
        db,
        "workflow.restore",
        "workflow_version",
        context.user.id,
        context.workspace_id,
        restored.id,
        {"source_version_id": historical.id},
    )
    db.commit()
    return {
        "version_id": restored.id,
        "version_number": restored.version_number,
        "dsl": restored.dsl,
    }


@router.post("/{app_id}/publish")
def publish_app(
    app_id: str,
    access_type: str = "INTERNAL",
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    application = _application(db, app_id, context.workspace_id)
    version = _current_version(db, application)
    impact = _publish_impact_payload(db, application)
    slug_base = (
        re.sub(r"[^a-z0-9-]+", "-", application.name.lower()).strip("-")
        or f"app-{application.id[:8]}"
    )
    existing = db.scalar(
        select(PublishedApp).where(
            PublishedApp.application_id == application.id, PublishedApp.deleted_at.is_(None)
        )
    )
    if existing:
        existing.version_id = version.id
        existing.is_active = True
        existing.access_type = access_type
        published = existing
    else:
        slug = slug_base
        if db.scalar(select(PublishedApp).where(PublishedApp.slug == slug)):
            slug = f"{slug_base}-{application.id[:6]}"
        published = PublishedApp(
            application_id=application.id,
            version_id=version.id,
            slug=slug,
            access_type=access_type,
            published_by=context.user.id,
        )
        db.add(published)
    version.is_published = True
    application.status = "PUBLISHED"
    environments = ensure_default_environments(db, application, context.user.id)
    dev = next(item for item in environments if item.name == "dev")
    deployment = request_deployment(
        db,
        application,
        dev,
        version,
        context.user.id,
        context.workspace_id,
        access_type=access_type,
    )
    audit(
        db,
        "application.publish",
        "published_app",
        context.user.id,
        context.workspace_id,
        application.id,
        {
            "version_id": version.id,
            "impact_report_id": impact["impact_report"]["report_id"],
            "impact_risk": impact["impact_report"]["risk"]["level"],
        },
    )
    db.commit()
    db.refresh(published)
    return {
        "id": published.id,
        "slug": published.slug,
        "url": f"/published/{published.slug}",
        "api_url": f"/api/public/apps/{published.slug}/runs",
        "version_id": version.id,
        "access_type": published.access_type,
        "environment_id": dev.id,
        "environment": dev.name,
        "deployment_id": deployment.id,
        "impact_report": impact["impact_report"],
    }


@router.post("/{app_id}/unpublish")
def unpublish_app(
    app_id: str,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Dict[str, bool]:
    application = _application(db, app_id, context.workspace_id)
    published = db.scalar(
        select(PublishedApp).where(
            PublishedApp.application_id == application.id, PublishedApp.deleted_at.is_(None)
        )
    )
    if published:
        published.is_active = False
    dev = db.scalar(
        select(Environment).where(
            Environment.application_id == application.id,
            Environment.name == "dev",
        )
    )
    if dev:
        dev.current_version_id = None
        for deployment in db.scalars(
            select(Deployment).where(
                Deployment.environment_id == dev.id,
                Deployment.status == "ACTIVE",
            )
        ):
            deployment.status = "SUPERSEDED"
    application.status = "DRAFT"
    audit(
        db,
        "application.unpublish",
        "published_app",
        context.user.id,
        context.workspace_id,
        application.id,
    )
    db.commit()
    return {"success": True}
