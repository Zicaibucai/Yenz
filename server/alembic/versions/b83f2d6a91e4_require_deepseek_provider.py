"""Require DeepSeek-backed environments and normalize legacy provider modes.

Revision ID: b83f2d6a91e4
Revises: a71e6c94d2bf
Create Date: 2026-07-29
"""

from alembic import op

revision = "b83f2d6a91e4"
down_revision = "a71e6c94d2bf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE environments SET model_provider_mode = 'WORKSPACE' "
        "WHERE model_provider_mode NOT IN ('WORKSPACE', 'CUSTOM')"
    )


def downgrade() -> None:
    pass
