"""Add invitation_codes table for owner-managed beta invitation codes.

Revision ID: 0006_invitation_codes
Revises: 0005_password_reset_tokens
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_invitation_codes"
down_revision = "0005_password_reset_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "invitation_codes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("max_uses", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("uses_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.Text(), nullable=True),
        sa.Column("revoked_at", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.CheckConstraint("max_uses >= 1", name="ck_invitation_codes_max_uses"),
        sa.CheckConstraint("uses_count >= 0", name="ck_invitation_codes_uses_count"),
    )
    op.create_index("idx_invitation_codes_created_at", "invitation_codes", ["created_at", "id"])


def downgrade() -> None:
    op.drop_index("idx_invitation_codes_created_at", table_name="invitation_codes")
    op.drop_table("invitation_codes")
