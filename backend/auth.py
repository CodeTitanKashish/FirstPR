import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from backend.config import (
    APP_ENV,
    BETA_INVITE_CODES,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    FRONTEND_ORIGINS,
    INVITE_ONLY_REGISTRATION,
    PASSWORD_RESET_TTL_MINUTES,
    PASSWORD_RESET_URL_BASE,
    SECRET_KEY,
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_DAYS,
    SESSION_REMEMBER_ME_DAYS,
)
from backend.ai_service import AIMentorRateLimitError
from backend.database import (
    get_db,
    invitation_codes,
    owner_audit_logs,
    owner_recovery_codes,
    password_reset_tokens,
    sessions,
    users,
)
from backend.rate_limit_service import SharedDBRateLimiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# Argon2id password hasher with OWASP-recommended defaults.
_password_hasher = PasswordHasher()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_session_token(raw_token: str) -> str:
    """Hash session tokens with HMAC-SHA256 before storing them in the database."""
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _set_session_cookie(response: Response, raw_token: str, max_age_seconds: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=max_age_seconds,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def _create_session(
    conn: Connection,
    user_id: int,
    remember_me: bool,
) -> tuple[str, int]:
    """Create a cryptographically random session and persist its HMAC hash."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_session_token(raw_token)
    days = SESSION_REMEMBER_ME_DAYS if remember_me else SESSION_MAX_AGE_DAYS
    max_age_seconds = days * 24 * 60 * 60
    now = _utc_now()
    expires_at = now + timedelta(seconds=max_age_seconds)

    # Prune expired sessions opportunistically.
    conn.execute(delete(sessions).where(sessions.c.expires_at <= now.isoformat()))
    conn.execute(
        insert(sessions).values(
            user_id=user_id,
            token_hash=token_hash,
            remember_me=1 if remember_me else 0,
            expires_at=expires_at.isoformat(),
            created_at=now.isoformat(),
        )
    )
    conn.commit()
    return raw_token, max_age_seconds


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)
    terms_accepted: bool
    invite_code: str | None = Field(default=None, max_length=128)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        has_letter = any(ch.isalpha() for ch in value)
        has_digit = any(ch.isdigit() for ch in value)
        if not (has_letter and has_digit):
            raise ValueError("Password must contain at least one letter and one number.")
        return value

    @field_validator("terms_accepted")
    @classmethod
    def validate_terms(cls, value: bool) -> bool:
        if not value:
            raise ValueError("You must accept the terms to create an account.")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)
    remember_me: bool = False
    mfa_code: str | None = Field(default=None, max_length=64)
    recovery_code: str | None = Field(default=None, max_length=64)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class UserPublic(BaseModel):
    """Public user profile — never includes password hashes, MFA secrets, or session tokens."""

    id: int
    full_name: str
    email: str
    role: str = "user"
    email_verified: bool = False
    mfa_enabled: bool = False
    created_at: str


class AuthMessage(BaseModel):
    message: str


def record_owner_audit(
    conn: Connection,
    *,
    actor_user_id: int | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Append an immutable audit log entry for owner/admin actions."""
    conn.execute(
        insert(owner_audit_logs).values(
            actor_user_id=actor_user_id,
            action=action.strip()[:120],
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            metadata_json=json.dumps(metadata or {}, sort_keys=True),
            ip_address=ip_address,
            created_at=_utc_now().isoformat(),
        )
    )


def _row_to_user(row: Any) -> UserPublic:
    return UserPublic(
        id=int(row["id"]),
        full_name=row["full_name"],
        email=row["email"],
        role=str(row.get("role", "user")),
        email_verified=bool(row.get("email_verified", 0)),
        mfa_enabled=bool(row.get("mfa_enabled", 0)),
        created_at=row["created_at"],
    )


def get_current_user(
    request: Request,
    conn: Connection = Depends(get_db),
) -> UserPublic:
    """Resolve the currently authenticated user from the HttpOnly session cookie."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )

    token_hash = _hash_session_token(raw_token)
    now_iso = _utc_now().isoformat()

    stmt = (
        select(
            users.c.id,
            users.c.full_name,
            users.c.email,
            users.c.role,
            users.c.email_verified,
            users.c.mfa_enabled,
            users.c.created_at,
        )
        .select_from(sessions.join(users, users.c.id == sessions.c.user_id))
        .where(sessions.c.token_hash == token_hash, sessions.c.expires_at > now_iso)
    )
    row = conn.execute(stmt).mappings().first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is invalid or expired.",
        )

    return _row_to_user(row)


def require_owner(
    current_user: UserPublic = Depends(get_current_user),
) -> UserPublic:
    """Enforce exclusive sole-owner authority with verified email and MFA."""
    if current_user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner authority is required.",
        )
    if not current_user.email_verified or not current_user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verified email and MFA are required for owner actions.",
        )
    return current_user


def require_admin_or_owner(
    current_user: UserPublic = Depends(get_current_user),
) -> UserPublic:
    """Allow owner or subordinate admin role only."""
    if current_user.role not in ("admin", "owner"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or owner authority is required.",
        )
    return current_user


def hash_invitation_code(raw_code: str) -> str:
    """HMAC-SHA256 of an invitation code; only this hash is stored."""
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        raw_code.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _is_valid_invite_code(provided: str | None) -> bool:
    if not provided or not provided.strip() or not BETA_INVITE_CODES:
        return False
    candidate = provided.strip()
    matched = False
    for allowed in BETA_INVITE_CODES:
        if hmac.compare_digest(candidate, allowed):
            matched = True
    return matched


def _is_active_db_invite_code(conn: Connection, provided: str | None, now_iso: str) -> bool:
    if not provided or not provided.strip():
        return False
    candidate_hash = hash_invitation_code(provided)
    row = (
        conn.execute(
            select(invitation_codes.c.id).where(
                invitation_codes.c.code_hash == candidate_hash,
                invitation_codes.c.revoked_at.is_(None),
                invitation_codes.c.uses_count < invitation_codes.c.max_uses,
                or_(
                    invitation_codes.c.expires_at.is_(None),
                    invitation_codes.c.expires_at > now_iso,
                ),
            )
        )
        .first()
    )
    return row is not None


def _claim_db_invite_code(conn: Connection, provided: str | None, now_iso: str) -> bool:
    """Atomically increment uses_count for a valid, unrevoked, unexpired DB invite code."""
    if not provided or not provided.strip():
        return False
    candidate_hash = hash_invitation_code(provided)
    result = conn.execute(
        update(invitation_codes)
        .where(
            invitation_codes.c.code_hash == candidate_hash,
            invitation_codes.c.revoked_at.is_(None),
            invitation_codes.c.uses_count < invitation_codes.c.max_uses,
            or_(
                invitation_codes.c.expires_at.is_(None),
                invitation_codes.c.expires_at > now_iso,
            ),
        )
        .values(uses_count=invitation_codes.c.uses_count + 1)
    )
    return bool(result.rowcount and result.rowcount > 0)


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    payload: RegisterRequest,
    response: Response,
    conn: Connection = Depends(get_db),
) -> UserPublic:
    """Create a new user account with an Argon2id password hash and start a session."""
    now_iso = _utc_now().isoformat()
    env_invite_valid = False
    db_invite_valid = False
    if INVITE_ONLY_REGISTRATION:
        db_invite_valid = _is_active_db_invite_code(conn, payload.invite_code, now_iso)
        if not db_invite_valid:
            env_invite_valid = _is_valid_invite_code(payload.invite_code)
        if not db_invite_valid and not env_invite_valid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="A valid invite code is required to register during the beta.",
            )

    if payload.password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match.",
        )

    existing = (
        conn.execute(select(users.c.id).where(users.c.email == payload.email))
        .mappings()
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    password_hash = _password_hasher.hash(payload.password)
    created_at = _utc_now().isoformat()

    try:
        if INVITE_ONLY_REGISTRATION and db_invite_valid:
            claimed = _claim_db_invite_code(conn, payload.invite_code, created_at)
            if not claimed:
                conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="A valid invite code is required to register during the beta.",
                )
        result = conn.execute(
            insert(users).values(
                full_name=payload.full_name,
                email=payload.email,
                password_hash=password_hash,
                terms_accepted=1,
                role="user",
                email_verified=0,
                mfa_enabled=0,
                created_at=created_at,
            )
        )
        conn.commit()
    except IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc

    user_id = int(result.inserted_primary_key[0])
    raw_token, max_age_seconds = _create_session(conn, user_id, remember_me=False)
    _set_session_cookie(response, raw_token, max_age_seconds)

    return UserPublic(
        id=user_id,
        full_name=payload.full_name,
        email=payload.email,
        created_at=created_at,
    )


_owner_login_mfa_limiter = SharedDBRateLimiter(
    scope="owner_login_mfa",
    per_minute=5,
    per_hour=15,
)


@router.post("/login", response_model=UserPublic)
def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_db),
) -> UserPublic:
    """Authenticate an existing user and issue a secure HttpOnly session cookie.

    For an owner account with MFA enabled, a valid TOTP code or unused single-use
    recovery code is required before any session is created.
    """
    row = (
        conn.execute(
            select(
                users.c.id,
                users.c.full_name,
                users.c.email,
                users.c.password_hash,
                users.c.role,
                users.c.email_verified,
                users.c.mfa_enabled,
                users.c.mfa_secret,
                users.c.created_at,
            ).where(users.c.email == payload.email)
        )
        .mappings()
        .first()
    )

    # Use a single generic message so login errors do not reveal whether an email exists.
    invalid_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password.",
    )

    if row is None:
        raise invalid_exc

    try:
        _password_hasher.verify(row["password_hash"], payload.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError) as exc:
        raise invalid_exc from exc

    user_id = int(row["id"])

    # Second-factor challenge for owner accounts with MFA enabled.
    # Normal users and not-yet-enrolled owners retain standard password login.
    if str(row["role"]) == "owner" and bool(row["mfa_enabled"]) and row["mfa_secret"]:
        mfa_code = (payload.mfa_code or "").strip()
        recovery_code = (payload.recovery_code or "").strip()
        if not mfa_code and not recovery_code:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="MFA verification code required.",
                headers={"X-MFA-Required": "true"},
            )

        try:
            _owner_login_mfa_limiter.check_and_record(user_id)
        except AIMentorRateLimitError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many MFA verification attempts. Please wait and try again later.",
            ) from exc

        from backend.owner_router import _hash_secret_value, verify_totp_code

        ip_key = _client_ip_key(request)
        if mfa_code:
            if not verify_totp_code(str(row["mfa_secret"]), mfa_code):
                record_owner_audit(
                    conn,
                    actor_user_id=user_id,
                    action="owner.login.mfa_failed",
                    target_type="user",
                    target_id=str(user_id),
                    ip_address=ip_key,
                )
                conn.commit()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid MFA verification code.",
                    headers={"X-MFA-Required": "true"},
                )
            record_owner_audit(
                conn,
                actor_user_id=user_id,
                action="owner.login.mfa_verified",
                target_type="user",
                target_id=str(user_id),
                ip_address=ip_key,
            )
            conn.commit()
        else:
            code_hash = _hash_secret_value(recovery_code.upper())
            now_iso = _utc_now().isoformat()
            cur = conn.execute(
                update(owner_recovery_codes)
                .where(
                    owner_recovery_codes.c.user_id == user_id,
                    owner_recovery_codes.c.code_hash == code_hash,
                    owner_recovery_codes.c.used_at.is_(None),
                )
                .values(used_at=now_iso)
            )
            if cur.rowcount != 1:
                record_owner_audit(
                    conn,
                    actor_user_id=user_id,
                    action="owner.login.recovery_failed",
                    target_type="user",
                    target_id=str(user_id),
                    ip_address=ip_key,
                )
                conn.commit()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or already-used recovery code.",
                    headers={"X-MFA-Required": "true"},
                )
            record_owner_audit(
                conn,
                actor_user_id=user_id,
                action="owner.login.recovery_consumed",
                target_type="user",
                target_id=str(user_id),
                ip_address=ip_key,
            )
            conn.commit()

    # Rehash automatically if Argon2 parameters are strengthened in the future.
    if _password_hasher.check_needs_rehash(row["password_hash"]):
        new_hash = _password_hasher.hash(payload.password)
        conn.execute(
            update(users)
            .where(users.c.id == row["id"])
            .values(password_hash=new_hash)
        )
        conn.commit()

    raw_token, max_age_seconds = _create_session(
        conn,
        user_id=user_id,
        remember_me=payload.remember_me,
    )
    _set_session_cookie(response, raw_token, max_age_seconds)

    return _row_to_user(row)


@router.post("/logout", response_model=AuthMessage)
def logout_user(
    request: Request,
    response: Response,
    conn: Connection = Depends(get_db),
) -> AuthMessage:
    """Invalidate the current server-side session and clear the session cookie."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        token_hash = _hash_session_token(raw_token)
        conn.execute(delete(sessions).where(sessions.c.token_hash == token_hash))
        conn.commit()

    _clear_session_cookie(response)
    return AuthMessage(message="Signed out successfully.")


@router.get("/me", response_model=UserPublic)
def read_current_user(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    """Return the profile of the currently authenticated user."""
    return current_user


# ---------------------------------------------------------------------------
# Forgot Password & Secure Password Reset
# ---------------------------------------------------------------------------

PASSWORD_RESET_WINDOW_SECONDS = 15 * 60
FORGOT_PASSWORD_IP_LIMIT = 5
FORGOT_PASSWORD_EMAIL_LIMIT = 3
RESET_PASSWORD_IP_LIMIT = 10

_NEUTRAL_RESET_MESSAGE = (
    "If an account matches that email address, a password reset link has been sent."
)

_reset_rate_lock = threading.Lock()
_forgot_ip_hits: dict[str, deque[float]] = defaultdict(deque)
_forgot_email_hits: dict[str, deque[float]] = defaultdict(deque)
_reset_ip_hits: dict[str, deque[float]] = defaultdict(deque)


def reset_password_reset_rate_limits() -> None:
    """Clear in-memory password-reset rate-limit buckets (for isolated tests)."""
    with _reset_rate_lock:
        _forgot_ip_hits.clear()
        _forgot_email_hits.clear()
        _reset_ip_hits.clear()


def _check_sliding_limit(
    buckets: dict[str, deque[float]],
    key: str,
    *,
    limit: int,
    window_seconds: int = PASSWORD_RESET_WINDOW_SECONDS,
) -> bool:
    """Return True if the request is allowed, False if rate limit is exceeded."""
    now = time.monotonic()
    cutoff = now - window_seconds
    with _reset_rate_lock:
        dq = buckets[key]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            return False
        dq.append(now)
        return True


def _client_ip_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:128]
    if request.client and request.client.host:
        return request.client.host[:128]
    return "unknown"


def _build_password_reset_url(raw_token: str) -> str:
    base = (PASSWORD_RESET_URL_BASE or "").strip().rstrip("/")
    if not base and FRONTEND_ORIGINS:
        base = f"{FRONTEND_ORIGINS[0].rstrip('/')}/reset-password"
    if not base:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset links are not configured.",
        )
    lowered = base.lower()
    if APP_ENV in {"staging", "production"}:
        if (
            not lowered.startswith("https://")
            or "localhost" in lowered
            or "127.0.0.1" in lowered
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Password reset URL must use a public HTTPS origin.",
            )
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}token={quote(raw_token, safe='')}"


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        has_letter = any(ch.isalpha() for ch in value)
        has_digit = any(ch.isdigit() for ch in value)
        if not (has_letter and has_digit):
            raise ValueError("Password must contain at least one letter and one number.")
        return value


@router.post("/forgot-password", response_model=AuthMessage)
def request_password_reset(
    payload: ForgotPasswordRequest,
    request: Request,
    conn: Connection = Depends(get_db),
) -> AuthMessage:
    """Request a password reset email without revealing whether the account exists."""
    ip_key = _client_ip_key(request)
    email_key = _hash_session_token(payload.email)

    if not _check_sliding_limit(_forgot_ip_hits, ip_key, limit=FORGOT_PASSWORD_IP_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset requests. Please wait and try again later.",
        )
    if not _check_sliding_limit(_forgot_email_hits, email_key, limit=FORGOT_PASSWORD_EMAIL_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset requests. Please wait and try again later.",
        )

    user_row = (
        conn.execute(select(users.c.id, users.c.email).where(users.c.email == payload.email))
        .mappings()
        .first()
    )
    if user_row is None:
        return AuthMessage(message=_NEUTRAL_RESET_MESSAGE)

    now = _utc_now()
    now_iso = now.isoformat()
    expires_at = (now + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES)).isoformat()
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_session_token(raw_token)
    user_id = int(user_row["id"])

    # Build reset URL before persisting token so misconfiguration fails cleanly.
    reset_url = _build_password_reset_url(raw_token)

    try:
        # Invalidate any previously issued unused tokens for this user and prune expired rows.
        conn.execute(
            delete(password_reset_tokens).where(
                (password_reset_tokens.c.expires_at <= now_iso)
                | (
                    (password_reset_tokens.c.user_id == user_id)
                    & (password_reset_tokens.c.used_at.is_(None))
                )
            )
        )
        conn.execute(
            insert(password_reset_tokens).values(
                user_id=user_id,
                token_hash=token_hash,
                expires_at=expires_at,
                created_at=now_iso,
            )
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error("Failed to persist password reset token.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process password reset request right now.",
        ) from exc

    from backend.owner_router import EmailDeliveryError, get_email_provider

    try:
        get_email_provider().send_password_reset(
            to_email=user_row["email"],
            reset_url=reset_url,
            expires_minutes=PASSWORD_RESET_TTL_MINUTES,
        )
    except EmailDeliveryError as exc:
        # Remove the newly created token so no orphaned active reset link remains.
        try:
            conn.execute(
                delete(password_reset_tokens).where(
                    password_reset_tokens.c.token_hash == token_hash
                )
            )
            conn.commit()
        except Exception:
            conn.rollback()
        logger.warning("Password reset email delivery failed.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send the password reset email right now. Please try again later.",
        ) from exc

    return AuthMessage(message=_NEUTRAL_RESET_MESSAGE)


@router.post("/reset-password", response_model=AuthMessage)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    conn: Connection = Depends(get_db),
) -> AuthMessage:
    """Atomically consume a single-use reset token, update password, and revoke all sessions."""
    ip_key = _client_ip_key(request)
    if not _check_sliding_limit(_reset_ip_hits, ip_key, limit=RESET_PASSWORD_IP_LIMIT):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset attempts. Please wait and try again later.",
        )

    if payload.password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match.",
        )

    token_hash = _hash_session_token(payload.token.strip())
    now_iso = _utc_now().isoformat()
    invalid_token_exc = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This password reset link is invalid or has expired. Please request a new one.",
    )

    try:
        # Atomic single-use claim: only one concurrent caller can achieve rowcount == 1.
        claim_result = conn.execute(
            update(password_reset_tokens)
            .where(
                password_reset_tokens.c.token_hash == token_hash,
                password_reset_tokens.c.used_at.is_(None),
                password_reset_tokens.c.expires_at > now_iso,
            )
            .values(used_at=now_iso)
        )
        if claim_result.rowcount != 1:
            conn.rollback()
            raise invalid_token_exc

        token_row = (
            conn.execute(
                select(password_reset_tokens.c.user_id).where(
                    password_reset_tokens.c.token_hash == token_hash
                )
            )
            .mappings()
            .first()
        )
        if token_row is None:
            conn.rollback()
            raise invalid_token_exc

        user_id = int(token_row["user_id"])
        user_row = (
            conn.execute(select(users.c.id, users.c.role).where(users.c.id == user_id))
            .mappings()
            .first()
        )
        if user_row is None:
            conn.rollback()
            raise invalid_token_exc

        # Update password hash only — MFA, role, and email verification remain intact.
        new_hash = _password_hasher.hash(payload.password)
        conn.execute(
            update(users).where(users.c.id == user_id).values(password_hash=new_hash)
        )

        # Invalidate all existing sessions and any other unused reset tokens.
        conn.execute(delete(sessions).where(sessions.c.user_id == user_id))
        conn.execute(
            update(password_reset_tokens)
            .where(
                password_reset_tokens.c.user_id == user_id,
                password_reset_tokens.c.used_at.is_(None),
            )
            .values(used_at=now_iso)
        )

        if user_row["role"] == "owner":
            record_owner_audit(
                conn,
                actor_user_id=user_id,
                action="owner.password_reset",
                target_type="user",
                target_id=str(user_id),
                metadata={"sessions_revoked": True},
                ip_address=ip_key,
            )

        conn.commit()
    except HTTPException:
        raise
    except Exception as exc:
        conn.rollback()
        logger.error("Password reset transaction failed.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to reset your password right now. Please try again.",
        ) from exc

    _clear_session_cookie(response)
    return AuthMessage(
        message="Your password has been reset successfully. Please sign in with your new password."
    )
