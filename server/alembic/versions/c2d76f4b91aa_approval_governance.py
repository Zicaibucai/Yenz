"""approval governance

Revision ID: c2d76f4b91aa
Revises: 9c41f5a82d10
Create Date: 2026-07-29
"""

from datetime import timedelta
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c2d76f4b91aa"
down_revision: Union[str, None] = "9c41f5a82d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "approval_tasks", sa.Column("output_key", sa.String(length=100), nullable=True)
    )
    op.add_column(
        "approval_tasks", sa.Column("original_output", sa.JSON(), nullable=True)
    )
    op.add_column(
        "approval_tasks", sa.Column("modified_output", sa.JSON(), nullable=True)
    )
    op.add_column(
        "approval_tasks",
        sa.Column(
            "assignment_type",
            sa.String(length=30),
            nullable=False,
            server_default="ROLE",
        ),
    )
    op.add_column(
        "approval_tasks",
        sa.Column("assigned_user_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "approval_tasks", sa.Column("assigned_role", sa.String(length=30), nullable=True)
    )
    op.add_column(
        "approval_tasks",
        sa.Column(
            "timeout_hours", sa.Integer(), nullable=False, server_default="72"
        ),
    )
    op.add_column(
        "approval_tasks", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "approval_tasks",
        sa.Column("overdue_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "approval_tasks",
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "approval_tasks",
        sa.Column("overdue_marked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        op.f("ix_approval_tasks_assigned_user_id"),
        "approval_tasks",
        ["assigned_user_id"],
    )

    connection = op.get_bind()
    metadata = sa.MetaData()
    tasks = sa.Table("approval_tasks", metadata, autoload_with=connection)
    for task in connection.execute(sa.select(tasks)).mappings():
        timeout_hours = 72
        connection.execute(
            tasks.update()
            .where(tasks.c.id == task["id"])
            .values(
                assignment_type="ROLE",
                assigned_role="EDITOR",
                timeout_hours=timeout_hours,
                due_at=task["created_at"] + timedelta(hours=timeout_hours),
                overdue_at=task["created_at"] + timedelta(hours=timeout_hours * 2),
            )
        )

    if connection.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_approval_tasks_assigned_user",
            "approval_tasks",
            "users",
            ["assigned_user_id"],
            ["id"],
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        op.drop_constraint(
            "fk_approval_tasks_assigned_user",
            "approval_tasks",
            type_="foreignkey",
        )
    op.drop_index(
        op.f("ix_approval_tasks_assigned_user_id"),
        table_name="approval_tasks",
    )
    op.drop_column("approval_tasks", "overdue_marked_at")
    op.drop_column("approval_tasks", "reminder_sent_at")
    op.drop_column("approval_tasks", "overdue_at")
    op.drop_column("approval_tasks", "due_at")
    op.drop_column("approval_tasks", "timeout_hours")
    op.drop_column("approval_tasks", "assigned_role")
    op.drop_column("approval_tasks", "assigned_user_id")
    op.drop_column("approval_tasks", "assignment_type")
    op.drop_column("approval_tasks", "modified_output")
    op.drop_column("approval_tasks", "original_output")
    op.drop_column("approval_tasks", "output_key")
