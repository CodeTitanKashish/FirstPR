"""Add object-storage key columns, owner recovery codes, and email verification tokens.

Revision ID: 0004_object_keys_and_owner_mfa
Revises: 0003_shared_rate_limits
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_object_keys_and_owner_mfa"
down_revision = "0003_shared_rate_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("code_suggestions") as batch_op:
        batch_op.add_column(sa.Column("original_object_key", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("proposed_object_key", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("diff_object_key", sa.Text(), nullable=True))

    with op.batch_alter_table("contribution_prepared_files") as batch_op:
        batch_op.add_column(sa.Column("original_object_key", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("proposed_object_key", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("diff_object_key", sa.Text(), nullable=True))

    op.create_table(
        "owner_recovery_codes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("used_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_owner_recovery_user", "owner_recovery_codes", ["user_id"])

    op.create_table(
        "email_verification_tokens",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("used_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_email_verify_user", "email_verification_tokens", ["user_id"])


def downgrade() -> None:
    op.drop_table("email_verification_tokens")
    op.drop_table("owner_recovery_codes")

    with op.batch_alter_table("contribution_prepared_files") as batch_op:
        batch_op.drop_column("diff_object_key")
        batch_op.drop_column("proposed_object_key")
        batch_op.drop_column("original_object_key")

    with op.batch_alter_table("code_suggestions") as batch_op:
        batch_op.drop_column("diff_object_key")
        batch_op.drop_column("proposed_object_key")
        batch_op.drop_column("original_object_key")
