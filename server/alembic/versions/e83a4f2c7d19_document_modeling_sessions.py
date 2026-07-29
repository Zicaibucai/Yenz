"""document modeling sessions

Revision ID: e83a4f2c7d19
Revises: c2d76f4b91aa
Create Date: 2026-07-29
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e83a4f2c7d19"
down_revision: Union[str, None] = "c2d76f4b91aa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "document_modeling_sessions",
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("application_name", sa.String(length=160), nullable=False),
        sa.Column("domain", sa.String(length=30), nullable=False),
        sa.Column("document_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("document_sha256", sa.String(length=64), nullable=False),
        sa.Column("segments", sa.JSON(), nullable=False),
        sa.Column("entities", sa.JSON(), nullable=True),
        sa.Column("confirmed_entities", sa.JSON(), nullable=True),
        sa.Column("relationships", sa.JSON(), nullable=True),
        sa.Column("confirmed_relationships", sa.JSON(), nullable=True),
        sa.Column("patch_draft", sa.JSON(), nullable=True),
        sa.Column("preview_dsl", sa.JSON(), nullable=True),
        sa.Column("validation", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("last_error", sa.JSON(), nullable=True),
        sa.Column("application_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_document_modeling_sessions_project_id"),
        "document_modeling_sessions",
        ["project_id"],
    )
    op.create_index(
        op.f("ix_document_modeling_sessions_workspace_id"),
        "document_modeling_sessions",
        ["workspace_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_document_modeling_sessions_workspace_id"),
        table_name="document_modeling_sessions",
    )
    op.drop_index(
        op.f("ix_document_modeling_sessions_project_id"),
        table_name="document_modeling_sessions",
    )
    op.drop_table("document_modeling_sessions")
