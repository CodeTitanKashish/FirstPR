import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from the workspace .env file (never committed to Git).
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is not set. Create a .env file from .env.example and provide a random SECRET_KEY."
    )

VALID_APP_ENVS = frozenset({"development", "test", "staging", "production"})
APP_ENV = os.getenv("APP_ENV", os.getenv("ENV", "development")).strip().lower()
if APP_ENV not in VALID_APP_ENVS:
    raise RuntimeError(
        f"Invalid APP_ENV '{APP_ENV}'. Expected one of: {', '.join(sorted(VALID_APP_ENVS))}."
    )


def _is_sqlite_url(url: str) -> bool:
    scheme = url.split(":", 1)[0].strip().lower()
    return scheme == "sqlite" or scheme.startswith("sqlite+")


def resolve_database_url(app_env: str | None = None, raw_url: str | None = None) -> str:
    """Validate and return the configured DATABASE_URL without logging secrets.

    - In production: DATABASE_URL is mandatory and SQLite is strictly prohibited.
    - In development/test: defaults to disposable in-memory SQLite so local
      development never silently creates a persistent user database on disk.
    """
    env = (app_env if app_env is not None else APP_ENV).strip().lower()
    if env not in VALID_APP_ENVS:
        raise RuntimeError(
            f"Invalid APP_ENV '{env}'. Expected one of: {', '.join(sorted(VALID_APP_ENVS))}."
        )

    url = (raw_url if raw_url is not None else os.getenv("DATABASE_URL", "")).strip()

    if env == "production":
        if not url:
            raise RuntimeError(
                "DATABASE_URL is required when APP_ENV=production. Configure managed PostgreSQL."
            )
        if _is_sqlite_url(url):
            raise RuntimeError(
                "SQLite is strictly prohibited in production (APP_ENV=production). "
                "Configure a managed PostgreSQL DATABASE_URL."
            )
        return url

    if env == "staging" and not url:
        raise RuntimeError(
            "DATABASE_URL is required when APP_ENV=staging. Configure staging PostgreSQL."
        )

    if not url:
        return "sqlite+pysqlite:///:memory:"

    return url


DATABASE_URL = resolve_database_url()
SESSION_COOKIE_NAME = os.getenv("SESSION_COOKIE_NAME", "firstpr_session").strip()
COOKIE_SECURE = _parse_bool(os.getenv("COOKIE_SECURE"), default=(APP_ENV == "production"))
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax").strip().lower()
SESSION_MAX_AGE_DAYS = int(os.getenv("SESSION_MAX_AGE_DAYS", "1"))
SESSION_REMEMBER_ME_DAYS = int(os.getenv("SESSION_REMEMBER_ME_DAYS", "30"))

_raw_origins = os.getenv(
    "FRONTEND_ORIGINS",
    "http://127.0.0.1:5173,http://localhost:5173",
)
FRONTEND_ORIGINS = [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]

# ---------------------------------------------------------------------------
# AI Issue Mentor configuration (safely disabled by default; optional)
# ---------------------------------------------------------------------------
AI_MENTOR_ENABLED = _parse_bool(os.getenv("AI_MENTOR_ENABLED"), default=False)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash").strip()
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "60.0"))
GEMINI_API_REVISION = os.getenv("GEMINI_API_REVISION", "2026-05-20").strip()

AI_MENTOR_RATE_LIMIT_PER_MIN = int(os.getenv("AI_MENTOR_RATE_LIMIT_PER_MIN", "5"))
AI_MENTOR_RATE_LIMIT_PER_HOUR = int(os.getenv("AI_MENTOR_RATE_LIMIT_PER_HOUR", "20"))
AI_MENTOR_CACHE_TTL_SECONDS = int(os.getenv("AI_MENTOR_CACHE_TTL_SECONDS", "900"))
AI_MENTOR_CACHE_MAX_ENTRIES = int(os.getenv("AI_MENTOR_CACHE_MAX_ENTRIES", "100"))

# Phase 7 AI Code Suggestions rate limits (per authenticated user)
AI_SUGGESTION_RATE_LIMIT_PER_MIN = int(os.getenv("AI_SUGGESTION_RATE_LIMIT_PER_MIN", "3"))
AI_SUGGESTION_RATE_LIMIT_PER_HOUR = int(os.getenv("AI_SUGGESTION_RATE_LIMIT_PER_HOUR", "10"))

# Cloudflare R2 private object storage configuration (production only).
R2_BUCKET = os.getenv("R2_BUCKET", "").strip()
R2_ENDPOINT_URL = os.getenv("R2_ENDPOINT_URL", "").strip()
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "").strip()
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
R2_REGION = os.getenv("R2_REGION", "auto").strip() or "auto"

# Optional server-side invite-only gate for staging / controlled beta.
INVITE_ONLY_REGISTRATION = _parse_bool(os.getenv("INVITE_ONLY_REGISTRATION"), default=False)
_raw_invite_codes = os.getenv("BETA_INVITE_CODES", "")
BETA_INVITE_CODES = tuple(
    code.strip() for code in _raw_invite_codes.split(",") if code.strip()
)

# Transactional email provider ('noop' allowed in dev/test only; 'resend' or 'maileroo' for staging/prod).
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "noop").strip().lower()
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
MAILEROO_API_KEY = os.getenv("MAILEROO_API_KEY", "").strip()
EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip()
EMAIL_FROM_NAME = os.getenv("EMAIL_FROM_NAME", "FirstPR").strip() or "FirstPR"
EMAIL_VERIFY_URL_BASE = os.getenv("EMAIL_VERIFY_URL_BASE", "").strip().rstrip("/")
PASSWORD_RESET_URL_BASE = os.getenv("PASSWORD_RESET_URL_BASE", "").strip().rstrip("/")
PASSWORD_RESET_TTL_MINUTES = int(os.getenv("PASSWORD_RESET_TTL_MINUTES", "30"))

# Optional server-side GitHub token (never exposed to frontend or required for public access).
# Raises GitHub REST API rate limit from 60 req/hr/IP (unauthenticated) to 5,000 req/hr.
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()


def validate_production_config(
    *,
    app_env: str | None = None,
    database_url: str | None = None,
    cookie_secure: bool | None = None,
    frontend_origins: list[str] | None = None,
    r2_bucket: str | None = None,
    r2_endpoint_url: str | None = None,
    r2_access_key_id: str | None = None,
    r2_secret_access_key: str | None = None,
    gemini_api_key: str | None = None,
    ai_mentor_enabled: bool | None = None,
    email_provider: str | None = None,
    resend_api_key: str | None = None,
    maileroo_api_key: str | None = None,
    email_from: str | None = None,
    email_verify_url_base: str | None = None,
) -> None:
    """Fail fast on insecure or incomplete staging/production configuration (never logs secrets)."""
    env = (app_env if app_env is not None else APP_ENV).strip().lower()
    if env not in {"staging", "production"}:
        return

    db_url = (database_url if database_url is not None else DATABASE_URL).strip()
    if not db_url:
        raise RuntimeError(f"DATABASE_URL is required in {env}.")
    if _is_sqlite_url(db_url):
        raise RuntimeError(f"SQLite DATABASE_URL is prohibited in {env}.")
    lowered_db = db_url.lower()
    if "sslmode=require" not in lowered_db and "sslmode=verify-full" not in lowered_db and "sslmode=verify-ca" not in lowered_db:
        raise RuntimeError(f"PostgreSQL DATABASE_URL must enforce TLS (sslmode=require) in {env}.")

    is_secure_cookie = COOKIE_SECURE if cookie_secure is None else bool(cookie_secure)
    if not is_secure_cookie:
        raise RuntimeError(f"COOKIE_SECURE must be true in {env}.")

    origins = FRONTEND_ORIGINS if frontend_origins is None else frontend_origins
    if not origins:
        raise RuntimeError(f"FRONTEND_ORIGINS must be configured in {env}.")
    for origin in origins:
        lo = origin.lower()
        if not lo.startswith("https://") or "localhost" in lo or "127.0.0.1" in lo:
            raise RuntimeError(
                f"FRONTEND_ORIGINS must use HTTPS and must not contain localhost/127.0.0.1 in {env}."
            )

    bucket = R2_BUCKET if r2_bucket is None else r2_bucket.strip()
    endpoint = R2_ENDPOINT_URL if r2_endpoint_url is None else r2_endpoint_url.strip()
    ak = R2_ACCESS_KEY_ID if r2_access_key_id is None else r2_access_key_id.strip()
    sk = R2_SECRET_ACCESS_KEY if r2_secret_access_key is None else r2_secret_access_key.strip()
    if not (bucket and endpoint and ak and sk):
        raise RuntimeError(
            f"Complete Cloudflare R2 configuration (R2_BUCKET, R2_ENDPOINT_URL, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY) is required in {env}."
        )
    if not endpoint.lower().startswith("https://"):
        raise RuntimeError(f"R2_ENDPOINT_URL must use HTTPS in {env}.")

    ai_enabled = AI_MENTOR_ENABLED if ai_mentor_enabled is None else bool(ai_mentor_enabled)
    gem_key = GEMINI_API_KEY if gemini_api_key is None else gemini_api_key.strip()
    if ai_enabled and not gem_key:
        raise RuntimeError(f"GEMINI_API_KEY is required in {env} when AI_MENTOR_ENABLED=true.")

    provider = (EMAIL_PROVIDER if email_provider is None else email_provider).strip().lower()
    if provider not in {"resend", "maileroo"}:
        raise RuntimeError(f"EMAIL_PROVIDER must be set to 'resend' or 'maileroo' in {env}.")
    if provider == "resend":
        api_key = (RESEND_API_KEY if resend_api_key is None else resend_api_key).strip()
        if not api_key:
            raise RuntimeError(f"RESEND_API_KEY is required in {env}.")
    else:
        api_key = (MAILEROO_API_KEY if maileroo_api_key is None else maileroo_api_key).strip()
        if not api_key:
            raise RuntimeError(f"MAILEROO_API_KEY is required in {env}.")
    sender = (EMAIL_FROM if email_from is None else email_from).strip()
    if not sender:
        raise RuntimeError(f"EMAIL_FROM is required in {env}.")
    verify_base = (EMAIL_VERIFY_URL_BASE if email_verify_url_base is None else email_verify_url_base).strip()
    lo_verify = verify_base.lower()
    if not verify_base or not lo_verify.startswith("https://") or "localhost" in lo_verify or "127.0.0.1" in lo_verify:
        raise RuntimeError(
            f"EMAIL_VERIFY_URL_BASE must be a non-empty HTTPS URL without localhost/127.0.0.1 in {env}."
        )
