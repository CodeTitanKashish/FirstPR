"""Add shared DB-backed rate_limit_events table for multi-instance enforcement.

Revision ID: 0003_shared_rate_limits
Revises: 0002_owner_authority
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_shared_rate_limits"
down_revision = "0002_owner_authority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("created_at_epoch", sa.Integer(), nullable=False),
    )
    op.create_index(
        "idx_rate_limit_user_scope_time",
        "rate_limit_events",
        ["user_id", "scope", "created_at_epoch"],
    )


def downgrade() -> None:
    op.drop_table("rate_limit_events")
