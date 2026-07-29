"""environment deployments

Revision ID: f4b8d2a91c63
Revises: e83a4f2c7d19
Create Date: 2026-07-29
"""

import re
import uuid
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f4b8d2a91c63"
down_revision: Union[str, None] = "e83a4f2c7d19"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ENV_NAMESPACE = uuid.UUID("725a17ef-dffd-42d7-80eb-372905ace2b7")


def _id(kind: str, application_id: str, name: str) -> str:
    return str(uuid.uuid5(ENV_NAMESPACE, f"{kind}:{application_id}:{name}"))


def _slug(name: str, application_id: str, environment: str) -> str:
    base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    if not base:
        base = "app"
    return f"{base[:100]}-{application_id[:6]}-{environment}"


def upgrade() -> None:
    op.create_table(
        "environments",
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=20), nullable=False),
        sa.Column("display_name", sa.String(length=50), nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("current_version_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("access_type", sa.String(length=20), nullable=False),
        sa.Column("model_provider_mode", sa.String(length=20), nullable=False),
        sa.Column("model_provider_id", sa.String(length=36), nullable=True),
        sa.Column("variables", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["current_version_id"], ["workflow_versions.id"]),
        sa.ForeignKeyConstraint(["model_provider_id"], ["model_providers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("application_id", "name"),
        sa.UniqueConstraint("slug"),
    )
    op.create_index(op.f("ix_environments_application_id"), "environments", ["application_id"])
    op.create_index(op.f("ix_environments_slug"), "environments", ["slug"])

    op.create_table(
        "deployments",
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("environment_id", sa.String(length=36), nullable=False),
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("requested_by", sa.String(length=36), nullable=False),
        sa.Column("approved_by", sa.String(length=36), nullable=True),
        sa.Column("approval_status", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("source_deployment_id", sa.String(length=36), nullable=True),
        sa.Column("access_type", sa.String(length=20), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["environment_id"], ["environments.id"]),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["source_deployment_id"], ["deployments.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["workflow_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_deployments_application_id"), "deployments", ["application_id"])
    op.create_index(op.f("ix_deployments_environment_id"), "deployments", ["environment_id"])
    op.create_index(op.f("ix_deployments_version_id"), "deployments", ["version_id"])

    op.add_column("runs", sa.Column("environment_id", sa.String(length=36), nullable=True))
    op.create_index(op.f("ix_runs_environment_id"), "runs", ["environment_id"])
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_runs_environment",
            "runs",
            "environments",
            ["environment_id"],
            ["id"],
        )

    metadata = sa.MetaData()
    applications = sa.Table("applications", metadata, autoload_with=connection)
    published_apps = sa.Table("published_apps", metadata, autoload_with=connection)
    environments = sa.Table("environments", metadata, autoload_with=connection)
    deployments = sa.Table("deployments", metadata, autoload_with=connection)
    now = datetime.now(timezone.utc)
    for application in connection.execute(sa.select(applications)).mappings():
        legacy = (
            connection.execute(
                sa.select(published_apps)
                .where(published_apps.c.application_id == application["id"])
                .where(published_apps.c.deleted_at.is_(None))
                .where(published_apps.c.is_active.is_(True))
                .order_by(published_apps.c.updated_at.desc())
            )
            .mappings()
            .first()
        )
        for name, display_name, provider_mode in (
            ("dev", "开发环境", "WORKSPACE"),
            ("staging", "预发布环境", "WORKSPACE"),
            ("prod", "生产环境", "WORKSPACE"),
        ):
            environment_id = _id("environment", application["id"], name)
            current_version_id = legacy["version_id"] if legacy and name == "prod" else None
            access_type = legacy["access_type"] if legacy and name == "prod" else "INTERNAL"
            connection.execute(
                environments.insert().values(
                    id=environment_id,
                    application_id=application["id"],
                    name=name,
                    display_name=display_name,
                    slug=_slug(application["name"], application["id"], name),
                    current_version_id=current_version_id,
                    status="ACTIVE",
                    access_type=access_type,
                    model_provider_mode=provider_mode,
                    variables={},
                    created_by=application["created_by"],
                    created_at=now,
                    updated_at=now,
                )
            )
            if current_version_id:
                connection.execute(
                    deployments.insert().values(
                        id=_id("deployment", application["id"], name),
                        application_id=application["id"],
                        environment_id=environment_id,
                        version_id=current_version_id,
                        requested_by=legacy["published_by"],
                        approved_by=legacy["published_by"],
                        approval_status="APPROVED",
                        status="ACTIVE",
                        action="DEPLOY",
                        access_type=access_type,
                        approved_at=legacy["updated_at"],
                        deployed_at=legacy["updated_at"],
                        created_at=legacy["created_at"],
                        updated_at=legacy["updated_at"],
                    )
                )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.drop_constraint("fk_runs_environment", "runs", type_="foreignkey")
    op.drop_index(op.f("ix_runs_environment_id"), table_name="runs")
    op.drop_column("runs", "environment_id")
    op.drop_index(op.f("ix_deployments_version_id"), table_name="deployments")
    op.drop_index(op.f("ix_deployments_environment_id"), table_name="deployments")
    op.drop_index(op.f("ix_deployments_application_id"), table_name="deployments")
    op.drop_table("deployments")
    op.drop_index(op.f("ix_environments_slug"), table_name="environments")
    op.drop_index(op.f("ix_environments_application_id"), table_name="environments")
    op.drop_table("environments")
