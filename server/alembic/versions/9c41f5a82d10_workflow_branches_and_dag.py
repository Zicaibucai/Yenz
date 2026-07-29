"""workflow branches and version DAG

Revision ID: 9c41f5a82d10
Revises: 6ee4c233d580
Create Date: 2026-07-29
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "9c41f5a82d10"
down_revision: Union[str, None] = "6ee4c233d580"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "branches",
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("base_version_id", sa.String(length=36), nullable=True),
        sa.Column("head_version_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("application_id", "name"),
    )
    op.create_index(op.f("ix_branches_application_id"), "branches", ["application_id"])
    op.add_column(
        "applications", sa.Column("current_branch_id", sa.String(length=36), nullable=True)
    )
    op.add_column("workflow_versions", sa.Column("branch_id", sa.String(length=36), nullable=True))
    op.create_index(
        op.f("ix_workflow_versions_branch_id"),
        "workflow_versions",
        ["branch_id"],
        unique=False,
    )
    op.create_table(
        "workflow_version_parents",
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("parent_version_id", sa.String(length=36), nullable=False),
        sa.Column("parent_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["parent_version_id"], ["workflow_versions.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["workflow_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_id", "parent_order"),
        sa.UniqueConstraint("version_id", "parent_version_id"),
    )
    op.create_index(
        op.f("ix_workflow_version_parents_parent_version_id"),
        "workflow_version_parents",
        ["parent_version_id"],
    )
    op.create_index(
        op.f("ix_workflow_version_parents_version_id"),
        "workflow_version_parents",
        ["version_id"],
    )

    connection = op.get_bind()
    metadata = sa.MetaData()
    applications = sa.Table("applications", metadata, autoload_with=connection)
    versions = sa.Table("workflow_versions", metadata, autoload_with=connection)
    branches = sa.Table("branches", metadata, autoload_with=connection)
    parents = sa.Table("workflow_version_parents", metadata, autoload_with=connection)

    for application in connection.execute(sa.select(applications)).mappings():
        app_versions = list(
            connection.execute(
                sa.select(versions)
                .where(versions.c.application_id == application["id"])
                .order_by(versions.c.version_number.asc())
            ).mappings()
        )
        branch_id = _uuid()
        head_id = (
            application["current_version_id"]
            or (app_versions[-1]["id"] if app_versions else None)
        )
        base_id = app_versions[0]["id"] if app_versions else None
        connection.execute(
            branches.insert().values(
                id=branch_id,
                application_id=application["id"],
                name="main",
                base_version_id=base_id,
                head_version_id=head_id,
                status="ACTIVE",
                created_by=application["created_by"],
                created_at=application["created_at"],
                updated_at=application["updated_at"],
            )
        )
        connection.execute(
            applications.update()
            .where(applications.c.id == application["id"])
            .values(current_branch_id=branch_id)
        )
        for index, version in enumerate(app_versions):
            connection.execute(
                versions.update()
                .where(versions.c.id == version["id"])
                .values(branch_id=branch_id)
            )
            if index:
                connection.execute(
                    parents.insert().values(
                        id=_uuid(),
                        version_id=version["id"],
                        parent_version_id=app_versions[index - 1]["id"],
                        parent_order=0,
                        created_at=version["created_at"],
                        updated_at=version["updated_at"],
                    )
                )

    if connection.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_applications_current_branch",
            "applications",
            "branches",
            ["current_branch_id"],
            ["id"],
            use_alter=True,
        )
        op.create_foreign_key(
            "fk_workflow_versions_branch",
            "workflow_versions",
            "branches",
            ["branch_id"],
            ["id"],
            use_alter=True,
        )
        op.create_foreign_key(
            "fk_branches_base_version",
            "branches",
            "workflow_versions",
            ["base_version_id"],
            ["id"],
            use_alter=True,
        )
        op.create_foreign_key(
            "fk_branches_head_version",
            "branches",
            "workflow_versions",
            ["head_version_id"],
            ["id"],
            use_alter=True,
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.drop_constraint(
            "fk_branches_head_version", "branches", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_branches_base_version", "branches", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_workflow_versions_branch", "workflow_versions", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_applications_current_branch", "applications", type_="foreignkey"
        )
    op.drop_index(
        op.f("ix_workflow_version_parents_version_id"),
        table_name="workflow_version_parents",
    )
    op.drop_index(
        op.f("ix_workflow_version_parents_parent_version_id"),
        table_name="workflow_version_parents",
    )
    op.drop_table("workflow_version_parents")
    op.drop_index(op.f("ix_workflow_versions_branch_id"), table_name="workflow_versions")
    op.drop_column("workflow_versions", "branch_id")
    op.drop_column("applications", "current_branch_id")
    op.drop_index(op.f("ix_branches_application_id"), table_name="branches")
    op.drop_table("branches")


def _uuid() -> str:
    import uuid

    return str(uuid.uuid4())
