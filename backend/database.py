"""SQLAlchemy 2 Core database layer supporting PostgreSQL (prod) and in-memory SQLite (tests).

Never silently creates a persistent local SQLite database file on disk.
Never runs migrations automatically against production on startup.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.engine.url import make_url
from sqlalchemy.pool import StaticPool

from backend.config import APP_ENV, DATABASE_URL, resolve_database_url

# ---------------------------------------------------------------------------
# Canonical 10-table SQLAlchemy 2 Core Schema (shared with Alembic)
# ---------------------------------------------------------------------------

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("full_name", Text, nullable=False),
    Column("email", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("terms_accepted", Integer, nullable=False, server_default="1"),
    Column("role", Text, nullable=False, server_default="user"),
    Column("email_verified", Integer, nullable=False, server_default="0"),
    Column("mfa_enabled", Integer, nullable=False, server_default="0"),
    Column("mfa_secret", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    CheckConstraint("role IN ('user', 'admin', 'owner')", name="ck_users_role"),
)

Index(
    "idx_single_owner",
    users.c.role,
    unique=True,
    sqlite_where=(users.c.role == "owner"),
    postgresql_where=(users.c.role == "owner"),
)

owner_audit_logs = Table(
    "owner_audit_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("actor_user_id", Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    Column("action", Text, nullable=False),
    Column("target_type", Text, nullable=True),
    Column("target_id", Text, nullable=True),
    Column("metadata_json", Text, nullable=False, server_default="{}"),
    Column("ip_address", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    Index("idx_owner_audit_actor", "actor_user_id"),
    Index("idx_owner_audit_created", "created_at", "id"),
)

rate_limit_events = Table(
    "rate_limit_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("scope", Text, nullable=False),
    Column("created_at_epoch", Integer, nullable=False),
    Index("idx_rate_limit_user_scope_time", "user_id", "scope", "created_at_epoch"),
)

owner_recovery_codes = Table(
    "owner_recovery_codes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("code_hash", Text, nullable=False, unique=True),
    Column("used_at", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    Index("idx_owner_recovery_user", "user_id"),
)

email_verification_tokens = Table(
    "email_verification_tokens",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("expires_at", Text, nullable=False),
    Column("used_at", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    Index("idx_email_verify_user", "user_id"),
)

password_reset_tokens = Table(
    "password_reset_tokens",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("expires_at", Text, nullable=False),
    Column("used_at", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    Index("idx_password_reset_user", "user_id"),
)

invitation_codes = Table(
    "invitation_codes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("code_hash", Text, nullable=False, unique=True),
    Column("max_uses", Integer, nullable=False, server_default="1"),
    Column("uses_count", Integer, nullable=False, server_default="0"),
    Column("expires_at", Text, nullable=True),
    Column("revoked_at", Text, nullable=True),
    Column("created_by_user_id", Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    Column("created_at", Text, nullable=False),
    CheckConstraint("max_uses >= 1", name="ck_invitation_codes_max_uses"),
    CheckConstraint("uses_count >= 0", name="ck_invitation_codes_uses_count"),
    Index("idx_invitation_codes_created_at", "created_at", "id"),
)

sessions = Table(
    "sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("remember_me", Integer, nullable=False, server_default="0"),
    Column("expires_at", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("idx_sessions_token_hash", "token_hash"),
    Index("idx_sessions_user_id", "user_id"),
)

saved_repositories = Table(
    "saved_repositories",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("owner", Text, nullable=False),
    Column("repo", Text, nullable=False),
    Column("html_url", Text, nullable=True),
    Column("description", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("user_id", "owner", "repo", name="uq_saved_repos_user_owner_repo"),
    Index("idx_saved_repos_user_id", "user_id"),
)

bookmarked_issues = Table(
    "bookmarked_issues",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("owner", Text, nullable=False),
    Column("repo", Text, nullable=False),
    Column("issue_number", Integer, nullable=False),
    Column("title", Text, nullable=True),
    Column("html_url", Text, nullable=True),
    Column("description_preview", Text, nullable=True),
    Column("labels_json", Text, nullable=False, server_default="[]"),
    Column("created_at", Text, nullable=False),
    UniqueConstraint(
        "user_id",
        "owner",
        "repo",
        "issue_number",
        name="uq_bookmarked_issues_user_repo_num",
    ),
    Index("idx_bookmarked_issues_user_id", "user_id"),
)

suggestion_sessions = Table(
    "suggestion_sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("owner", Text, nullable=False),
    Column("repo", Text, nullable=False),
    Column("issue_number", Integer, nullable=False),
    Column("issue_title", Text, nullable=False),
    Column("issue_updated_at", Text, nullable=False),
    Column("base_ref", Text, nullable=False),
    Column("base_commit_sha", Text, nullable=False),
    Column("overall_summary", Text, nullable=False),
    Column("limitations", Text, nullable=False),
    Column("provider", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Index("idx_suggestion_sessions_user_created", "user_id", "created_at", "id"),
)

code_suggestions = Table(
    "code_suggestions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "session_id",
        Integer,
        ForeignKey("suggestion_sessions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("file_path", Text, nullable=False),
    Column("change_type", Text, nullable=False),
    Column("original_blob_sha", Text, nullable=True),
    Column("original_content", Text, nullable=True),
    Column("proposed_content", Text, nullable=False),
    Column("unified_diff", Text, nullable=False),
    Column("original_object_key", Text, nullable=True),
    Column("proposed_object_key", Text, nullable=True),
    Column("diff_object_key", Text, nullable=True),
    Column("explanation", Text, nullable=False),
    Column("rationale", Text, nullable=False),
    Column("risks_json", Text, nullable=False, server_default="[]"),
    Column("test_guidance_json", Text, nullable=False, server_default="[]"),
    Column("status", Text, nullable=False, server_default="pending"),
    Column("decision_note", Text, nullable=True),
    Column("decided_at", Text, nullable=True),
    Column("approved_content_sha256", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("session_id", "file_path", name="uq_code_suggestions_session_path"),
    CheckConstraint("change_type IN ('modify', 'create')", name="ck_code_suggestions_change_type"),
    CheckConstraint(
        "status IN ('pending', 'approved', 'rejected')",
        name="ck_code_suggestions_status",
    ),
    Index("idx_code_suggestions_session_id", "session_id"),
    Index("idx_code_suggestions_user_id", "user_id"),
)

contribution_preparations = Table(
    "contribution_preparations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column(
        "session_id",
        Integer,
        ForeignKey("suggestion_sessions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("owner", Text, nullable=False),
    Column("repo", Text, nullable=False),
    Column("issue_number", Integer, nullable=False),
    Column("issue_title", Text, nullable=False),
    Column("base_ref", Text, nullable=False),
    Column("base_commit_sha", Text, nullable=False),
    Column("workspace_key", Text, nullable=False, unique=True),
    Column("workspace_status", Text, nullable=False),
    Column("overall_status", Text, nullable=False),
    Column("approval_verified", Integer, nullable=False, server_default="0"),
    Column("snapshot_verified", Integer, nullable=False, server_default="0"),
    Column("workspace_isolated", Integer, nullable=False, server_default="0"),
    Column("original_repo_preserved", Integer, nullable=False, server_default="1"),
    Column("warnings_json", Text, nullable=False, server_default="[]"),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint(
        "workspace_status IN ('active', 'cleaned', 'failed')",
        name="ck_contribution_preps_workspace_status",
    ),
    CheckConstraint(
        "overall_status IN ('prepared', 'prepared_with_warnings', 'blocked', 'failed')",
        name="ck_contribution_preps_overall_status",
    ),
    Index("idx_contribution_preps_user_created", "user_id", "created_at", "id"),
    Index("idx_contribution_preps_session_id", "session_id"),
)

contribution_prepared_files = Table(
    "contribution_prepared_files",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "preparation_id",
        Integer,
        ForeignKey("contribution_preparations.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "suggestion_id",
        Integer,
        ForeignKey("code_suggestions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("file_path", Text, nullable=False),
    Column("change_type", Text, nullable=False),
    Column("original_blob_sha", Text, nullable=True),
    Column("approved_content_sha256", Text, nullable=False),
    Column("original_content", Text, nullable=True),
    Column("proposed_content", Text, nullable=False),
    Column("unified_diff", Text, nullable=False),
    Column("original_object_key", Text, nullable=True),
    Column("proposed_object_key", Text, nullable=True),
    Column("diff_object_key", Text, nullable=True),
    Column("lines_added", Integer, nullable=False, server_default="0"),
    Column("lines_removed", Integer, nullable=False, server_default="0"),
    Column("size_bytes", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, nullable=False),
    UniqueConstraint("preparation_id", "file_path", name="uq_contribution_files_prep_path"),
    CheckConstraint(
        "change_type IN ('modify', 'create')",
        name="ck_contribution_files_change_type",
    ),
    Index("idx_contribution_files_prep_id", "preparation_id"),
    Index("idx_contribution_files_user_id", "user_id"),
)

contribution_validation_checks = Table(
    "contribution_validation_checks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "preparation_id",
        Integer,
        ForeignKey("contribution_preparations.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("check_name", Text, nullable=False),
    Column("category", Text, nullable=False),
    Column("file_path", Text, nullable=True),
    Column("status", Text, nullable=False),
    Column("message", Text, nullable=False),
    Column("duration_ms", Integer, nullable=True),
    Column("executed_at", Text, nullable=False),
    CheckConstraint(
        "category IN ('integrity', 'syntax', 'project_tests')",
        name="ck_contribution_checks_category",
    ),
    CheckConstraint(
        "status IN ('passed', 'failed', 'skipped', 'unsupported', 'not_run')",
        name="ck_contribution_checks_status",
    ),
    Index("idx_contribution_checks_prep_id", "preparation_id"),
    Index("idx_contribution_checks_user_id", "user_id"),
)

pr_preparations = Table(
    "pr_preparations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column(
        "preparation_id",
        Integer,
        ForeignKey("contribution_preparations.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("owner", Text, nullable=False),
    Column("repo", Text, nullable=False),
    Column("issue_number", Integer, nullable=False),
    Column("base_ref", Text, nullable=False),
    Column("base_commit_sha", Text, nullable=False),
    Column("proposed_branch_name", Text, nullable=False),
    Column("pr_title", Text, nullable=False),
    Column("pr_body", Text, nullable=False),
    Column("package_sha256", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="draft"),
    Column("approval_note", Text, nullable=True),
    Column("approved_at", Text, nullable=True),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
    CheckConstraint(
        "status IN ('draft', 'approved', 'rejected', 'stale')",
        name="ck_pr_preparations_status",
    ),
    Index("idx_pr_preps_user_created", "user_id", "created_at", "id"),
    Index("idx_pr_preps_preparation_id", "preparation_id"),
)


# ---------------------------------------------------------------------------
# Engine lifecycle, URL safety, and connection pooling
# ---------------------------------------------------------------------------


def redact_database_url(url: str) -> str:
    """Return a URL string with any password masked for safe logging/errors."""
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:
        return "<invalid-database-url>"


def is_sqlite_engine(target_engine: Engine) -> bool:
    return target_engine.dialect.name == "sqlite"


def assert_test_database_safe(database_url: str, app_env: str = APP_ENV) -> None:
    """Prevent test suites from ever connecting to a production database."""
    if app_env == "production":
        raise RuntimeError(
            "Refusing to run tests while APP_ENV=production."
        )
    lowered = database_url.lower()
    if "prod" in lowered and not lowered.startswith("sqlite"):
        raise RuntimeError(
            f"Refusing to run tests against a potential production database: {redact_database_url(database_url)}"
        )


def _is_in_memory_sqlite_url(url: str) -> bool:
    try:
        parsed = make_url(url)
    except Exception:
        return False
    return parsed.get_backend_name() == "sqlite" and (
        not parsed.database or parsed.database == ":memory:"
    )


def create_db_engine(
    database_url: str | None = None,
    *,
    app_env: str | None = None,
) -> Engine:
    """Create a configured SQLAlchemy 2 Engine with dialect-appropriate pooling."""
    env = (app_env if app_env is not None else APP_ENV).strip().lower()
    resolved_url = resolve_database_url(app_env=env, raw_url=database_url)

    parsed = make_url(resolved_url)
    backend_name = parsed.get_backend_name()

    kwargs: dict[str, Any] = {"future": True}

    if backend_name == "sqlite":
        connect_args: dict[str, Any] = {"check_same_thread": False}
        kwargs["connect_args"] = connect_args
        if _is_in_memory_sqlite_url(resolved_url):
            kwargs["poolclass"] = StaticPool
    else:
        # PostgreSQL / production pooling settings.
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
        kwargs["pool_recycle"] = 1800

    eng = create_engine(resolved_url, **kwargs)

    if backend_name == "sqlite":
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys = ON;")
            finally:
                cursor.close()

    return eng


# Module-level active engine (defaults to disposable in-memory SQLite in dev/test).
_engine: Engine = create_db_engine(DATABASE_URL, app_env=APP_ENV)


def get_engine() -> Engine:
    """Return the active SQLAlchemy 2 Engine."""
    return _engine


def reset_engine(database_url: str | None = None, *, app_env: str | None = None) -> Engine:
    """Dispose the current engine and replace it (used by isolated test fixtures)."""
    global _engine
    old = _engine
    new_engine = create_db_engine(database_url, app_env=app_env)
    _engine = new_engine
    old.dispose()
    return _engine


def init_db(*, target_engine: Engine | None = None) -> None:
    """Initialize schema for disposable dev/test SQLite databases only.

    In staging/production, schema changes MUST be applied via Alembic migrations
    — never automatically during application startup.
    """
    eng = target_engine or _engine
    if APP_ENV in {"staging", "production"}:
        return
    if is_sqlite_engine(eng):
        metadata.create_all(eng)


def get_db() -> Generator[Connection, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy 2 Core Connection."""
    with _engine.connect() as conn:
        yield conn
