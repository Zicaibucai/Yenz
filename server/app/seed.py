import hashlib
import shutil
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.domain.dsl import ApplicationDSL
from app.models import (
    Application,
    FileRecord,
    ModelProviderRecord,
    Project,
    PublishedApp,
    ToolRecord,
    User,
    Workspace,
    WorkspaceMember,
)
from app.services.deployment_service import ensure_default_environments, request_deployment
from app.services.security import hash_password
from app.services.templates import data_quality_dsl
from app.services.version_control import ensure_main_branch, initialize_application_version


def seed() -> None:
    settings = get_settings()
    if not settings.demo_seed_allowed:
        # Production deployments must not carry the well-known demo credentials.
        return
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "demo@yenz.ai"))
        if not user:
            user = User(
                email="demo@yenz.ai",
                name="Yenz Demo",
                password_hash=hash_password("Yenz123!"),
            )
            db.add(user)
            db.flush()
        workspace = db.scalar(select(Workspace).where(Workspace.slug == "yenz-demo"))
        if not workspace:
            workspace = Workspace(name="Yenz Studio 演示空间", slug="yenz-demo")
            db.add(workspace)
            db.flush()
        member = db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == user.id,
            )
        )
        if not member:
            db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="ADMIN"))
        project = db.scalar(
            select(Project).where(
                Project.workspace_id == workspace.id,
                Project.name == "企业 AI 应用示例",
                Project.deleted_at.is_(None),
            )
        )
        if not project:
            project = Project(
                workspace_id=workspace.id,
                name="企业 AI 应用示例",
                description="用于体验可视化编排、Vibe Coding、运行调试与发布。",
                color="#2563eb",
                created_by=user.id,
            )
            db.add(project)
            db.flush()
        application = db.scalar(
            select(Application).where(
                Application.workspace_id == workspace.id,
                Application.name == "项目数据质量巡检应用",
                Application.deleted_at.is_(None),
            )
        )
        if not application:
            application = Application(
                workspace_id=workspace.id,
                project_id=project.id,
                name="项目数据质量巡检应用",
                description="上传项目台账，检查数据质量并经负责人审批后导出报告。",
                app_type="DATA_APP",
                status="PUBLISHED",
                created_by=user.id,
            )
            db.add(application)
            db.flush()
            dsl = ApplicationDSL.model_validate(data_quality_dsl())
            version = initialize_application_version(
                db,
                application,
                dsl,
                user.id,
                "内置数据质量巡检示例",
            )
            version.is_published = True
            db.add(
                PublishedApp(
                    application_id=application.id,
                    version_id=version.id,
                    slug="project-data-quality",
                    access_type="INTERNAL",
                    is_active=True,
                    published_by=user.id,
                )
            )
            environments = ensure_default_environments(db, application, user.id)
            prod = next(item for item in environments if item.name == "prod")
            deployment = request_deployment(
                db,
                application,
                prod,
                version,
                user.id,
                workspace.id,
                access_type="INTERNAL",
            )
            # Built-in seed data is pre-approved by the workspace administrator.
            from app.services.deployment_service import activate_deployment

            activate_deployment(
                db, application, prod, deployment, user.id, workspace.id
            )
        else:
            ensure_main_branch(db, application, user.id)
            ensure_default_environments(db, application, user.id)
        provider = db.scalar(
            select(ModelProviderRecord).where(
                ModelProviderRecord.workspace_id == workspace.id,
                ModelProviderRecord.deleted_at.is_(None),
            )
        )
        if not provider:
            db.add(
                ModelProviderRecord(
                    workspace_id=workspace.id,
                    provider=settings.resolved_llm_provider,
                    display_name=settings.resolved_llm_provider.title(),
                    base_url=settings.resolved_llm_base_url,
                    model=settings.resolved_llm_model,
                    fast_model=settings.resolved_llm_fast_model,
                    is_active=True,
                )
            )
        tool = db.scalar(
            select(ToolRecord).where(
                ToolRecord.workspace_id == workspace.id,
                ToolRecord.name == "安全 HTTP 请求",
                ToolRecord.deleted_at.is_(None),
            )
        )
        if not tool:
            db.add(
                ToolRecord(
                    workspace_id=workspace.id,
                    name="安全 HTTP 请求",
                    tool_type="HTTP",
                    config={"ssrf_protection": True, "timeout_seconds": 30},
                )
            )

        sample_source = Path(__file__).parent / "sample_data" / "project-ledger.csv"
        storage = Path(get_settings().storage_dir)
        storage.mkdir(parents=True, exist_ok=True)
        content = sample_source.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        file_record = db.scalar(
            select(FileRecord).where(
                FileRecord.workspace_id == workspace.id,
                FileRecord.sha256 == checksum,
                FileRecord.deleted_at.is_(None),
            )
        )
        if not file_record:
            stored_name = "sample-project-ledger.csv"
            shutil.copyfile(sample_source, storage / stored_name)
            db.add(
                FileRecord(
                    workspace_id=workspace.id,
                    uploaded_by=user.id,
                    original_name="project-ledger.csv",
                    stored_name=stored_name,
                    content_type="text/csv",
                    size_bytes=len(content),
                    sha256=checksum,
                )
            )
        db.commit()


if __name__ == "__main__":
    seed()
