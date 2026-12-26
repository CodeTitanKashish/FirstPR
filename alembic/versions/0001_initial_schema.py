"""Initial 10-table FirstPR schema (PostgreSQL & SQLite compatible).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("terms_accepted", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.Text(), nullable=False),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("remember_me", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_sessions_token_hash", "sessions", ["token_hash"])
    op.create_index("idx_sessions_user_id", "sessions", ["user_id"])

    op.create_table(
        "saved_repositories",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=False),
        sa.Column("html_url", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("user_id", "owner", "repo", name="uq_saved_repos_user_owner_repo"),
    )
    op.create_index("idx_saved_repos_user_id", "saved_repositories", ["user_id"])

    op.create_table(
        "bookmarked_issues",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("html_url", sa.Text(), nullable=True),
        sa.Column("description_preview", sa.Text(), nullable=True),
        sa.Column("labels_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("user_id", "owner", "repo", "issue_number", name="uq_bookmarked_issues_user_repo_num"),
    )
    op.create_index("idx_bookmarked_issues_user_id", "bookmarked_issues", ["user_id"])

    op.create_table(
        "suggestion_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("issue_title", sa.Text(), nullable=False),
        sa.Column("issue_updated_at", sa.Text(), nullable=False),
        sa.Column("base_ref", sa.Text(), nullable=False),
        sa.Column("base_commit_sha", sa.Text(), nullable=False),
        sa.Column("overall_summary", sa.Text(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index("idx_suggestion_sessions_user_created", "suggestion_sessions", ["user_id", "created_at", "id"])

    op.create_table(
        "code_suggestions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("suggestion_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("change_type", sa.Text(), nullable=False),
        sa.Column("original_blob_sha", sa.Text(), nullable=True),
        sa.Column("original_content", sa.Text(), nullable=True),
        sa.Column("proposed_content", sa.Text(), nullable=False),
        sa.Column("unified_diff", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("risks_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("test_guidance_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.Text(), nullable=True),
        sa.Column("approved_content_sha256", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("session_id", "file_path", name="uq_code_suggestions_session_path"),
        sa.CheckConstraint("change_type IN ('modify', 'create')", name="ck_code_suggestions_change_type"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_code_suggestions_status"),
    )
    op.create_index("idx_code_suggestions_session_id", "code_suggestions", ["session_id"])
    op.create_index("idx_code_suggestions_user_id", "code_suggestions", ["user_id"])

    op.create_table(
        "contribution_preparations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("suggestion_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("issue_title", sa.Text(), nullable=False),
        sa.Column("base_ref", sa.Text(), nullable=False),
        sa.Column("base_commit_sha", sa.Text(), nullable=False),
        sa.Column("workspace_key", sa.Text(), nullable=False, unique=True),
        sa.Column("workspace_status", sa.Text(), nullable=False),
        sa.Column("overall_status", sa.Text(), nullable=False),
        sa.Column("approval_verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot_verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("workspace_isolated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("original_repo_preserved", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("warnings_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("workspace_status IN ('active', 'cleaned', 'failed')", name="ck_contribution_preps_workspace_status"),
        sa.CheckConstraint("overall_status IN ('prepared', 'prepared_with_warnings', 'blocked', 'failed')", name="ck_contribution_preps_overall_status"),
    )
    op.create_index("idx_contribution_preps_user_created", "contribution_preparations", ["user_id", "created_at", "id"])
    op.create_index("idx_contribution_preps_session_id", "contribution_preparations", ["session_id"])

    op.create_table(
        "contribution_prepared_files",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("preparation_id", sa.Integer(), sa.ForeignKey("contribution_preparations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("suggestion_id", sa.Integer(), sa.ForeignKey("code_suggestions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("change_type", sa.Text(), nullable=False),
        sa.Column("original_blob_sha", sa.Text(), nullable=True),
        sa.Column("approved_content_sha256", sa.Text(), nullable=False),
        sa.Column("original_content", sa.Text(), nullable=True),
        sa.Column("proposed_content", sa.Text(), nullable=False),
        sa.Column("unified_diff", sa.Text(), nullable=False),
        sa.Column("lines_added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lines_removed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("preparation_id", "file_path", name="uq_contribution_files_prep_path"),
        sa.CheckConstraint("change_type IN ('modify', 'create')", name="ck_contribution_files_change_type"),
    )
    op.create_index("idx_contribution_files_prep_id", "contribution_prepared_files", ["preparation_id"])
    op.create_index("idx_contribution_files_user_id", "contribution_prepared_files", ["user_id"])

    op.create_table(
        "contribution_validation_checks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("preparation_id", sa.Integer(), sa.ForeignKey("contribution_preparations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("check_name", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("executed_at", sa.Text(), nullable=False),
        sa.CheckConstraint("category IN ('integrity', 'syntax', 'project_tests')", name="ck_contribution_checks_category"),
        sa.CheckConstraint("status IN ('passed', 'failed', 'skipped', 'unsupported', 'not_run')", name="ck_contribution_checks_status"),
    )
    op.create_index("idx_contribution_checks_prep_id", "contribution_validation_checks", ["preparation_id"])
    op.create_index("idx_contribution_checks_user_id", "contribution_validation_checks", ["user_id"])

    op.create_table(
        "pr_preparations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("preparation_id", sa.Integer(), sa.ForeignKey("contribution_preparations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("repo", sa.Text(), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("base_ref", sa.Text(), nullable=False),
        sa.Column("base_commit_sha", sa.Text(), nullable=False),
        sa.Column("proposed_branch_name", sa.Text(), nullable=False),
        sa.Column("pr_title", sa.Text(), nullable=False),
        sa.Column("pr_body", sa.Text(), nullable=False),
        sa.Column("package_sha256", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="draft"),
        sa.Column("approval_note", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'approved', 'rejected', 'stale')", name="ck_pr_preparations_status"),
    )
    op.create_index("idx_pr_preps_user_created", "pr_preparations", ["user_id", "created_at", "id"])
    op.create_index("idx_pr_preps_preparation_id", "pr_preparations", ["preparation_id"])


def downgrade() -> None:
    op.drop_table("pr_preparations")
    op.drop_table("contribution_validation_checks")
    op.drop_table("contribution_prepared_files")
    op.drop_table("contribution_preparations")
    op.drop_table("code_suggestions")
    op.drop_table("suggestion_sessions")
    op.drop_table("bookmarked_issues")
    op.drop_table("saved_repositories")
    op.drop_table("sessions")
    op.drop_table("users")
