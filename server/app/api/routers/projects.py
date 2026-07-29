from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import RequestContext, get_context, require_min_role
from app.database import get_db
from app.models import Project, utcnow
from app.schemas import ProjectCreate, ProjectResponse, ProjectUpdate
from app.services.audit import audit

router = APIRouter(prefix="/api/projects", tags=["项目"])


def _project(db: Session, project_id: str, workspace_id: str) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
            Project.deleted_at.is_(None),
        )
    )
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="项目不存在")
    return project


@router.get("", response_model=List[ProjectResponse])
def list_projects(
    context: RequestContext = Depends(get_context), db: Session = Depends(get_db)
) -> List[Project]:
    return list(
        db.scalars(
            select(Project)
            .where(Project.workspace_id == context.workspace_id, Project.deleted_at.is_(None))
            .order_by(Project.updated_at.desc())
        )
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Project:
    project = Project(
        workspace_id=context.workspace_id,
        created_by=context.user.id,
        **payload.model_dump(),
    )
    db.add(project)
    db.flush()
    audit(db, "project.create", "project", context.user.id, context.workspace_id, project.id)
    db.commit()
    db.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    context: RequestContext = Depends(get_context),
    db: Session = Depends(get_db),
) -> Project:
    return _project(db, project_id, context.workspace_id)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    context: RequestContext = Depends(require_min_role("EDITOR")),
    db: Session = Depends(get_db),
) -> Project:
    project = _project(db, project_id, context.workspace_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    audit(db, "project.update", "project", context.user.id, context.workspace_id, project.id)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    context: RequestContext = Depends(require_min_role("ADMIN")),
    db: Session = Depends(get_db),
) -> None:
    project = _project(db, project_id, context.workspace_id)
    project.deleted_at = utcnow()
    audit(db, "project.delete", "project", context.user.id, context.workspace_id, project.id)
    db.commit()
