"""Add sole-owner authority columns, singleton index, and append-only audit log.

Revision ID: 0002_owner_authority
Revises: 0001_initial_schema
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_owner_authority"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("role", sa.Text(), nullable=False, server_default="user"))
        batch_op.add_column(sa.Column("email_verified", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("mfa_enabled", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("mfa_secret", sa.Text(), nullable=True))
        batch_op.create_check_constraint("ck_users_role", "role IN ('user', 'admin', 'owner')")

    op.create_index(
        "idx_single_owner",
        "users",
        ["role"],
        unique=True,
        sqlite_where=sa.text("role = 'owner'"),
        postgresql_where=sa.text("role = 'owner'"),
    )

    op.create_table(
        "owner_audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=True),
        sa.Column("target_id", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_owner_audit_actor", "owner_audit_logs", ["actor_user_id"])
    op.create_index("idx_owner_audit_created", "owner_audit_logs", ["created_at", "id"])


def downgrade() -> None:
    op.drop_table("owner_audit_logs")
    op.drop_index("idx_single_owner", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.drop_column("mfa_secret")
        batch_op.drop_column("mfa_enabled")
        batch_op.drop_column("email_verified")
        batch_op.drop_column("role")
