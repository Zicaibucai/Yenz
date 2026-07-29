"""knowledge retrieval and snapshots

Revision ID: a71e6c94d2bf
Revises: f4b8d2a91c63
Create Date: 2026-07-29
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a71e6c94d2bf"
down_revision: Union[str, None] = "f4b8d2a91c63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "split_strategy",
            sa.String(length=30),
            nullable=False,
            server_default="PARAGRAPH",
        ),
        sa.Column(
            "chunk_size", sa.Integer(), nullable=False, server_default="800"
        ),
        sa.Column("overlap", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="READY"),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("uploaded_by", sa.String(length=36), nullable=False),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_knowledge_documents_application_id"),
        "knowledge_documents",
        ["application_id"],
    )
    op.create_index(
        op.f("ix_knowledge_documents_workspace_id"),
        "knowledge_documents",
        ["workspace_id"],
    )

    op.create_table(
        "knowledge_chunks",
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading_path", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["document_id"], ["knowledge_documents.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "ordinal"),
    )
    op.create_index(
        op.f("ix_knowledge_chunks_application_id"),
        "knowledge_chunks",
        ["application_id"],
    )
    op.create_index(
        op.f("ix_knowledge_chunks_document_id"),
        "knowledge_chunks",
        ["document_id"],
    )

    op.create_table(
        "knowledge_snapshots",
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("documents", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("chunks", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["workflow_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_knowledge_snapshots_application_id"),
        "knowledge_snapshots",
        ["application_id"],
    )
    op.create_index(
        op.f("ix_knowledge_snapshots_version_id"),
        "knowledge_snapshots",
        ["version_id"],
    )

    op.add_column(
        "deployments",
        sa.Column("knowledge_snapshot_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "runs",
        sa.Column("knowledge_snapshot_id", sa.String(length=36), nullable=True),
    )
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_deployments_knowledge_snapshot",
            "deployments",
            "knowledge_snapshots",
            ["knowledge_snapshot_id"],
            ["id"],
        )
        op.create_foreign_key(
            "fk_runs_knowledge_snapshot",
            "runs",
            "knowledge_snapshots",
            ["knowledge_snapshot_id"],
            ["id"],
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.drop_constraint(
            "fk_runs_knowledge_snapshot", "runs", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_deployments_knowledge_snapshot",
            "deployments",
            type_="foreignkey",
        )
    op.drop_column("runs", "knowledge_snapshot_id")
    op.drop_column("deployments", "knowledge_snapshot_id")
    op.drop_index(
        op.f("ix_knowledge_snapshots_version_id"),
        table_name="knowledge_snapshots",
    )
    op.drop_index(
        op.f("ix_knowledge_snapshots_application_id"),
        table_name="knowledge_snapshots",
    )
    op.drop_table("knowledge_snapshots")
    op.drop_index(
        op.f("ix_knowledge_chunks_document_id"),
        table_name="knowledge_chunks",
    )
    op.drop_index(
        op.f("ix_knowledge_chunks_application_id"),
        table_name="knowledge_chunks",
    )
    op.drop_table("knowledge_chunks")
    op.drop_index(
        op.f("ix_knowledge_documents_workspace_id"),
        table_name="knowledge_documents",
    )
    op.drop_index(
        op.f("ix_knowledge_documents_application_id"),
        table_name="knowledge_documents",
    )
    op.drop_table("knowledge_documents")
