from __future__ import annotations

import re
from collections import deque
from typing import Iterable, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.dsl import ApplicationDSL
from app.models import (
    Application,
    Branch,
    WorkflowVersion,
    WorkflowVersionParent,
)
from app.services.dsl_diff import readable_change_summary

BRANCH_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")


def ensure_main_branch(db: Session, application: Application, user_id: str) -> Branch:
    branch = db.scalar(
        select(Branch).where(
            Branch.application_id == application.id,
            Branch.name == "main",
        )
    )
    if branch:
        if not application.current_branch_id:
            application.current_branch_id = branch.id
        if not application.current_version_id and branch.head_version_id:
            application.current_version_id = branch.head_version_id
        return branch

    versions = list(
        db.scalars(
            select(WorkflowVersion)
            .where(WorkflowVersion.application_id == application.id)
            .order_by(WorkflowVersion.version_number.asc())
        )
    )
    head = (
        next((item for item in versions if item.id == application.current_version_id), None)
        or (versions[-1] if versions else None)
    )
    branch = Branch(
        application_id=application.id,
        name="main",
        base_version_id=versions[0].id if versions else None,
        head_version_id=head.id if head else None,
        status="ACTIVE",
        created_by=user_id,
    )
    db.add(branch)
    db.flush()
    for index, version in enumerate(versions):
        if not version.branch_id:
            version.branch_id = branch.id
        if index and not db.scalar(
            select(WorkflowVersionParent).where(
                WorkflowVersionParent.version_id == version.id
            )
        ):
            db.add(
                WorkflowVersionParent(
                    version_id=version.id,
                    parent_version_id=versions[index - 1].id,
                    parent_order=0,
                )
            )
    application.current_branch_id = branch.id
    if head:
        application.current_version_id = head.id
    db.flush()
    return branch


def initialize_application_version(
    db: Session,
    application: Application,
    dsl: ApplicationDSL,
    user_id: str,
    summary: str,
) -> WorkflowVersion:
    branch = Branch(
        application_id=application.id,
        name="main",
        status="ACTIVE",
        created_by=user_id,
    )
    db.add(branch)
    db.flush()
    version = _new_version(
        db,
        application,
        branch,
        dsl,
        user_id,
        summary=summary,
        parent_ids=[],
    )
    branch.base_version_id = version.id
    branch.head_version_id = version.id
    application.current_branch_id = branch.id
    application.current_version_id = version.id
    db.flush()
    return version


def current_branch(db: Session, application: Application, user_id: str) -> Branch:
    ensure_main_branch(db, application, user_id)
    branch = db.get(Branch, application.current_branch_id) if application.current_branch_id else None
    if not branch or branch.application_id != application.id or branch.status != "ACTIVE":
        branch = db.scalar(
            select(Branch).where(
                Branch.application_id == application.id,
                Branch.name == "main",
                Branch.status == "ACTIVE",
            )
        )
    if not branch:
        raise ValueError("应用没有可用分支")
    if application.current_branch_id != branch.id:
        application.current_branch_id = branch.id
        application.current_version_id = branch.head_version_id
    return branch


def create_version(
    db: Session,
    application: Application,
    dsl: ApplicationDSL,
    user_id: str,
    summary: str,
    *,
    branch: Branch | None = None,
    additional_parent_ids: Iterable[str] | None = None,
) -> WorkflowVersion:
    branch = branch or current_branch(db, application, user_id)
    if branch.application_id != application.id:
        raise ValueError("分支不属于当前应用")
    parent_ids = [branch.head_version_id] if branch.head_version_id else []
    parent_ids.extend(additional_parent_ids or [])
    parent_ids = list(dict.fromkeys(item for item in parent_ids if item))
    version = _new_version(
        db,
        application,
        branch,
        dsl,
        user_id,
        summary=summary,
        parent_ids=parent_ids,
    )
    if not branch.base_version_id:
        branch.base_version_id = version.id
    branch.head_version_id = version.id
    if application.current_branch_id == branch.id:
        application.current_version_id = version.id
    db.flush()
    return version


def create_branch(
    db: Session,
    application: Application,
    name: str,
    from_version: WorkflowVersion,
    user_id: str,
) -> Branch:
    normalized = name.strip()
    if not BRANCH_NAME_PATTERN.fullmatch(normalized):
        raise ValueError("分支名只能包含字母、数字、点、斜杠、下划线和连字符")
    if normalized == "main":
        raise ValueError("main 分支已由系统保留")
    if from_version.application_id != application.id:
        raise ValueError("基版本不属于当前应用")
    if db.scalar(
        select(Branch).where(
            Branch.application_id == application.id,
            Branch.name == normalized,
        )
    ):
        raise ValueError("分支名已存在")
    branch = Branch(
        application_id=application.id,
        name=normalized,
        base_version_id=from_version.id,
        head_version_id=from_version.id,
        status="ACTIVE",
        created_by=user_id,
    )
    db.add(branch)
    db.flush()
    return branch


def switch_branch(db: Session, application: Application, branch: Branch) -> None:
    if branch.application_id != application.id or branch.status != "ACTIVE":
        raise ValueError("分支不存在或不可用")
    if not branch.head_version_id:
        raise ValueError("分支尚无头版本")
    application.current_branch_id = branch.id
    application.current_version_id = branch.head_version_id
    db.flush()


def version_parent_ids(db: Session, version_id: str) -> List[str]:
    return list(
        db.scalars(
            select(WorkflowVersionParent.parent_version_id)
            .where(WorkflowVersionParent.version_id == version_id)
            .order_by(WorkflowVersionParent.parent_order.asc())
        )
    )


def common_ancestor(
    db: Session, ours_version_id: str, theirs_version_id: str
) -> WorkflowVersion | None:
    ours_distances = _ancestor_distances(db, ours_version_id)
    theirs_distances = _ancestor_distances(db, theirs_version_id)
    common = set(ours_distances) & set(theirs_distances)
    if not common:
        return None
    ancestor_id = min(
        common,
        key=lambda item: (
            max(ours_distances[item], theirs_distances[item]),
            ours_distances[item] + theirs_distances[item],
            item,
        ),
    )
    return db.get(WorkflowVersion, ancestor_id)


def _ancestor_distances(db: Session, version_id: str) -> dict[str, int]:
    distances = {version_id: 0}
    queue = deque([version_id])
    while queue:
        current = queue.popleft()
        distance = distances[current]
        for parent_id in version_parent_ids(db, current):
            if parent_id not in distances or distance + 1 < distances[parent_id]:
                distances[parent_id] = distance + 1
                queue.append(parent_id)
    return distances


def _new_version(
    db: Session,
    application: Application,
    branch: Branch,
    dsl: ApplicationDSL,
    user_id: str,
    *,
    summary: str,
    parent_ids: List[str],
) -> WorkflowVersion:
    for parent_id in parent_ids:
        parent = db.get(WorkflowVersion, parent_id)
        if not parent or parent.application_id != application.id:
            raise ValueError("版本父节点不存在或属于其他应用")
    next_number = (
        db.scalar(
            select(func.max(WorkflowVersion.version_number)).where(
                WorkflowVersion.application_id == application.id
            )
        )
        or 0
    ) + 1
    raw = dsl.model_dump(mode="json")
    raw["metadata"]["version"] = next_number
    parent = db.get(WorkflowVersion, parent_ids[0]) if parent_ids else None
    generated_summary = (
        readable_change_summary(parent.dsl, raw, summary)
        if parent
        else (summary.strip() or "创建应用")
    )
    raw["metadata"]["change_summary"] = generated_summary
    version = WorkflowVersion(
        application_id=application.id,
        branch_id=branch.id,
        version_number=next_number,
        dsl=raw,
        change_summary=generated_summary,
        created_by=user_id,
    )
    db.add(version)
    db.flush()
    for order, parent_id in enumerate(parent_ids):
        db.add(
            WorkflowVersionParent(
                version_id=version.id,
                parent_version_id=parent_id,
                parent_order=order,
            )
        )
    return version
