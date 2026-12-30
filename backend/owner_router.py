"""Owner security, RFC 6238 TOTP MFA, recovery codes, email verification, and audit API.

- No default owner credentials or public owner-promotion endpoints.
- Recovery codes are SHA-256 hashed and single-use.
- Email verification uses a provider abstraction (NoOpEmailProvider in dev/test;
  never sends real emails without explicit provider configuration).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from typing import Any
from urllib.parse import quote, urlparse, urlunparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.engine import Connection

from backend.ai_service import AIMentorRateLimitError
from backend.auth import (
    UserPublic,
    get_current_user,
    hash_invitation_code,
    record_owner_audit,
    require_owner,
)
from backend.rate_limit_service import SharedDBRateLimiter
from backend.config import (
    AI_MENTOR_ENABLED,
    APP_ENV,
    EMAIL_FROM,
    EMAIL_FROM_NAME,
    EMAIL_PROVIDER,
    EMAIL_VERIFY_URL_BASE,
    MAILEROO_API_KEY,
    RESEND_API_KEY,
    SECRET_KEY,
)
from backend.database import (
    bookmarked_issues,
    code_suggestions,
    contribution_preparations,
    email_verification_tokens,
    get_db,
    invitation_codes,
    owner_audit_logs,
    owner_recovery_codes,
    pr_preparations,
    saved_repositories,
    sessions,
    suggestion_sessions,
    users,
)

router = APIRouter(prefix="/api/owner", tags=["Owner Security"])

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
RECOVERY_CODE_COUNT = 8
EMAIL_VERIFY_TTL_HOURS = 24

_mfa_verify_limiter = SharedDBRateLimiter(
    scope="owner_mfa_verify",
    per_minute=5,
    per_hour=15,
)
_recovery_consume_limiter = SharedDBRateLimiter(
    scope="owner_recovery_consume",
    per_minute=5,
    per_hour=15,
)
_email_verify_request_limiter = SharedDBRateLimiter(
    scope="owner_email_verify",
    per_minute=2,
    per_hour=5,
)


def _enforce_rate_limit(limiter: SharedDBRateLimiter, user_id: int, detail: str) -> None:
    try:
        limiter.check_and_record(user_id)
    except AIMentorRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
        ) from exc


# ---------------------------------------------------------------------------
# Pure-stdlib RFC 6238 TOTP helpers (zero external dependencies)
# ---------------------------------------------------------------------------


def generate_totp_secret() -> str:
    """Return a 160-bit base32-encoded TOTP secret."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_at(secret_b32: str, counter: int) -> str:
    padded = secret_b32.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def verify_totp_code(
    secret_b32: str,
    code: str,
    *,
    now_epoch: float | None = None,
    window: int = 1,
) -> bool:
    """Verify a 6-digit RFC 6238 TOTP code in constant time with ±window drift."""
    clean_code = (code or "").strip()
    if len(clean_code) != TOTP_DIGITS or not clean_code.isdigit():
        return False
    ts = int(now_epoch if now_epoch is not None else time.time())
    current_counter = ts // TOTP_PERIOD_SECONDS
    for delta in range(-window, window + 1):
        expected = _totp_at(secret_b32, current_counter + delta)
        if hmac.compare_digest(clean_code, expected):
            return True
    return False


def _hash_secret_value(raw_value: str) -> str:
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        raw_value.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _generate_recovery_code() -> str:
    return secrets.token_hex(6).upper()


# ---------------------------------------------------------------------------
# Email verification provider abstraction (no real emails sent in dev/test)
# ---------------------------------------------------------------------------


RESEND_API_URL = "https://api.resend.com/emails"
MAILEROO_API_URL = "https://smtp.maileroo.com/api/v2/emails"
EMAIL_REQUEST_TIMEOUT = 10.0


class EmailDeliveryError(RuntimeError):
    """Raised when the transactional email provider fails to send a message."""


def _build_verification_url(verify_url_base: str, verification_token: str) -> str:
    """Build a safe frontend /verify-email link even if base omits or mis-sets the path."""
    raw_base = (verify_url_base or "").strip()
    parsed = urlparse(raw_base)
    path = (parsed.path or "").rstrip("/")
    if not path or path == "/api/owner/email/confirm" or path.startswith("/api/"):
        path = "/verify-email"
    normalized_base = urlunparse(parsed._replace(path=path, fragment=""))
    sep = "&" if "?" in normalized_base else "?"
    return f"{normalized_base}{sep}token={quote(verification_token, safe='')}"


class EmailVerificationProvider(ABC):
    @abstractmethod
    def send_verification(self, *, to_email: str, verification_token: str) -> None:
        """Deliver a verification token to the user's email address."""

    @abstractmethod
    def send_password_reset(self, *, to_email: str, reset_url: str, expires_minutes: int) -> None:
        """Deliver a password reset link to the user's email address."""


class NoOpEmailProvider(EmailVerificationProvider):
    """Safe default provider restricted to development/test environments."""

    def send_verification(self, *, to_email: str, verification_token: str) -> None:
        return None

    def send_password_reset(self, *, to_email: str, reset_url: str, expires_minutes: int) -> None:
        return None


class ResendEmailVerificationProvider(EmailVerificationProvider):
    """Transactional email delivery via Resend HTTPS API using httpx."""

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        verify_url_base: str = "",
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._from_email = (from_email or "").strip()
        self._verify_url_base = (verify_url_base or "").strip().rstrip("/")
        self._injected_client = client
        if not self._api_key or not self._from_email:
            raise EmailDeliveryError(
                "Resend email provider requires RESEND_API_KEY and EMAIL_FROM."
            )

    def _post_email(self, *, to_email: str, subject: str, text: str) -> None:
        payload = {
            "from": self._from_email,
            "to": [to_email],
            "subject": subject,
            "text": text,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._injected_client is not None:
                response = self._injected_client.post(
                    RESEND_API_URL,
                    headers=headers,
                    json=payload,
                    timeout=EMAIL_REQUEST_TIMEOUT,
                )
            else:
                with httpx.Client(timeout=EMAIL_REQUEST_TIMEOUT) as client:
                    response = client.post(
                        RESEND_API_URL,
                        headers=headers,
                        json=payload,
                    )
        except httpx.TimeoutException as exc:
            raise EmailDeliveryError("Email provider request timed out.") from exc
        except httpx.RequestError as exc:
            raise EmailDeliveryError("Unable to reach the email provider.") from exc

        if response.status_code not in (200, 201, 202):
            raise EmailDeliveryError(
                f"Email provider rejected the email (status {response.status_code})."
            )

    def send_verification(self, *, to_email: str, verification_token: str) -> None:
        if self._verify_url_base:
            verify_link = _build_verification_url(self._verify_url_base, verification_token)
            body_text = (
                "Verify your FirstPR email address by opening this link:\n\n"
                f"{verify_link}\n\n"
                f"This link expires in {EMAIL_VERIFY_TTL_HOURS} hours."
            )
        else:
            body_text = (
                "Your FirstPR email verification token is:\n\n"
                f"{verification_token}\n\n"
                f"This token expires in {EMAIL_VERIFY_TTL_HOURS} hours."
            )

        self._post_email(
            to_email=to_email,
            subject="Verify your FirstPR email address",
            text=body_text,
        )

    def send_password_reset(self, *, to_email: str, reset_url: str, expires_minutes: int) -> None:
        body_text = (
            "We received a request to reset your FirstPR password.\n\n"
            f"Reset your password using this link:\n\n{reset_url}\n\n"
            f"This link expires in {expires_minutes} minutes and can only be used once.\n\n"
            "If you did not request a password reset, you can safely ignore this email."
        )
        self._post_email(
            to_email=to_email,
            subject="Reset your FirstPR password",
            text=body_text,
        )


class MailerooEmailVerificationProvider(EmailVerificationProvider):
    """Transactional email delivery via Maileroo Email API v2 using httpx."""

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        from_name: str = "FirstPR",
        verify_url_base: str = "",
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        raw_from = (from_email or "").strip()
        parsed_name, parsed_addr = parseaddr(raw_from)
        self._from_address = (parsed_addr or raw_from).strip()
        self._from_name = (parsed_name or from_name or "FirstPR").strip()
        self._verify_url_base = (verify_url_base or "").strip().rstrip("/")
        self._injected_client = client
        if not self._api_key or not self._from_address:
            raise EmailDeliveryError(
                "Maileroo email provider requires MAILEROO_API_KEY and EMAIL_FROM."
            )

    def _post_email(self, *, to_email: str, subject: str, text: str) -> None:
        payload = {
            "from": {
                "address": self._from_address,
                "display_name": self._from_name,
            },
            "to": [{"address": to_email.strip()}],
            "subject": subject,
            "plain": text,
        }
        headers = {
            "X-Api-Key": self._api_key,
            "Content-Type": "application/json",
        }

        try:
            if self._injected_client is not None:
                response = self._injected_client.post(
                    MAILEROO_API_URL,
                    headers=headers,
                    json=payload,
                    timeout=EMAIL_REQUEST_TIMEOUT,
                )
            else:
                with httpx.Client(timeout=EMAIL_REQUEST_TIMEOUT) as client:
                    response = client.post(
                        MAILEROO_API_URL,
                        headers=headers,
                        json=payload,
                    )
        except httpx.TimeoutException as exc:
            raise EmailDeliveryError("Email provider request timed out.") from exc
        except httpx.RequestError as exc:
            raise EmailDeliveryError("Unable to reach the email provider.") from exc

        if response.status_code not in (200, 201, 202):
            raise EmailDeliveryError(
                f"Email provider rejected the email (status {response.status_code})."
            )

        try:
            body = response.json()
        except ValueError:
            return
        if isinstance(body, dict) and body.get("success") is False:
            raise EmailDeliveryError("Email provider reported failure accepting the email.")

    def send_verification(self, *, to_email: str, verification_token: str) -> None:
        if self._verify_url_base:
            verify_link = _build_verification_url(self._verify_url_base, verification_token)
            body_text = (
                "Verify your FirstPR email address by opening this link:\n\n"
                f"{verify_link}\n\n"
                f"This link expires in {EMAIL_VERIFY_TTL_HOURS} hours."
            )
        else:
            body_text = (
                "Your FirstPR email verification token is:\n\n"
                f"{verification_token}\n\n"
                f"This token expires in {EMAIL_VERIFY_TTL_HOURS} hours."
            )

        self._post_email(
            to_email=to_email,
            subject="Verify your FirstPR email address",
            text=body_text,
        )

    def send_password_reset(self, *, to_email: str, reset_url: str, expires_minutes: int) -> None:
        body_text = (
            "We received a request to reset your FirstPR password.\n\n"
            f"Reset your password using this link:\n\n{reset_url}\n\n"
            f"This link expires in {expires_minutes} minutes and can only be used once.\n\n"
            "If you did not request a password reset, you can safely ignore this email."
        )
        self._post_email(
            to_email=to_email,
            subject="Reset your FirstPR password",
            text=body_text,
        )


_email_provider: EmailVerificationProvider | None = None


def get_email_provider() -> EmailVerificationProvider:
    """Return the configured email verification provider.

    NoOpEmailProvider is strictly restricted to development/test environments.
    """
    if _email_provider is not None:
        return _email_provider
    if EMAIL_PROVIDER == "resend":
        return ResendEmailVerificationProvider(
            api_key=RESEND_API_KEY,
            from_email=EMAIL_FROM,
            verify_url_base=EMAIL_VERIFY_URL_BASE,
        )
    if EMAIL_PROVIDER == "maileroo":
        return MailerooEmailVerificationProvider(
            api_key=MAILEROO_API_KEY,
            from_email=EMAIL_FROM,
            from_name=EMAIL_FROM_NAME,
            verify_url_base=EMAIL_VERIFY_URL_BASE,
        )
    if APP_ENV in {"staging", "production"}:
        raise EmailDeliveryError(
            "A real email verification provider (EMAIL_PROVIDER=resend or maileroo) is required in staging and production."
        )
    return NoOpEmailProvider()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class MFAEnrollResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MFAVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=6, max_length=6)


class MFAVerifyResponse(BaseModel):
    mfa_enabled: bool
    recovery_codes: list[str]


class RecoveryCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=6, max_length=64)


class EmailVerifyConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(..., min_length=16, max_length=200)


class AuditLogEntry(BaseModel):
    id: int
    actor_user_id: int | None
    action: str
    target_type: str | None
    target_id: str | None
    metadata_json: str
    created_at: str


class OwnerOverviewResponse(BaseModel):
    total_users: int
    verified_users: int
    active_sessions: int
    saved_repositories: int
    bookmarked_issues: int
    suggestion_sessions: int
    code_suggestions: int
    contribution_preparations: int
    pr_preparations: int
    ai_mentor_enabled: bool
    app_env: str
    email_provider: str


class OwnerUserDirectoryEntry(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    email_verified: bool
    mfa_enabled: bool
    active_sessions: int
    created_at: str


class OwnerUsersResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[OwnerUserDirectoryEntry]


class RevokeSessionsResponse(BaseModel):
    user_id: int
    revoked_sessions: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/mfa/enroll", response_model=MFAEnrollResponse)
def enroll_owner_mfa(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> MFAEnrollResponse:
    """Start RFC 6238 TOTP MFA enrollment for the sole owner account only."""
    if current_user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MFA enrollment endpoint is restricted to the owner account.",
        )
    if current_user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already enabled. Use a verified recovery flow before re-enrolling.",
        )

    secret = generate_totp_secret()
    cur = conn.execute(
        update(users)
        .where(
            users.c.id == current_user.id,
            users.c.role == "owner",
            users.c.mfa_enabled == 0,
        )
        .values(mfa_secret=secret, mfa_enabled=0)
    )
    if cur.rowcount == 0:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already enabled. Use a verified recovery flow before re-enrolling.",
        )
    record_owner_audit(
        conn,
        actor_user_id=current_user.id,
        action="owner.mfa.enroll_started",
        target_type="user",
        target_id=str(current_user.id),
    )
    conn.commit()

    uri = (
        f"otpauth://totp/FirstPR:{current_user.email}"
        f"?secret={secret}&issuer=FirstPR&digits={TOTP_DIGITS}&period={TOTP_PERIOD_SECONDS}"
    )
    return MFAEnrollResponse(secret=secret, otpauth_uri=uri)


@router.post("/mfa/verify", response_model=MFAVerifyResponse)
def verify_owner_mfa(
    payload: MFAVerifyRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> MFAVerifyResponse:
    """Verify TOTP code, enable MFA, and issue hashed single-use recovery codes."""
    if current_user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner authority is required.",
        )
    _enforce_rate_limit(
        _mfa_verify_limiter,
        current_user.id,
        "Too many MFA verification attempts. Please wait and try again later.",
    )

    row = (
        conn.execute(select(users.c.mfa_secret).where(users.c.id == current_user.id))
        .mappings()
        .first()
    )
    if not row or not row["mfa_secret"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA enrollment has not been started.",
        )

    if not verify_totp_code(str(row["mfa_secret"]), payload.code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid TOTP verification code.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    plain_codes = [_generate_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]

    conn.execute(
        update(users)
        .where(users.c.id == current_user.id, users.c.role == "owner")
        .values(mfa_enabled=1)
    )
    conn.execute(
        delete(owner_recovery_codes).where(owner_recovery_codes.c.user_id == current_user.id)
    )
    for code in plain_codes:
        conn.execute(
            insert(owner_recovery_codes).values(
                user_id=current_user.id,
                code_hash=_hash_secret_value(code),
                used_at=None,
                created_at=now_iso,
            )
        )
    record_owner_audit(
        conn,
        actor_user_id=current_user.id,
        action="owner.mfa.enabled",
        target_type="user",
        target_id=str(current_user.id),
        metadata={"recovery_codes_issued": len(plain_codes)},
    )
    conn.commit()
    return MFAVerifyResponse(mfa_enabled=True, recovery_codes=plain_codes)


@router.post("/recovery/consume")
def consume_owner_recovery_code(
    payload: RecoveryCodeRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Consume a single-use hashed recovery code (owner account only)."""
    if current_user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner authority is required.",
        )
    _enforce_rate_limit(
        _mfa_verify_limiter,
        current_user.id,
        "Too many MFA verification attempts. Please wait and try again later.",
    )

    code_hash = _hash_secret_value(payload.code.upper())
    _enforce_rate_limit(
        _recovery_consume_limiter,
        current_user.id,
        "Too many recovery code attempts. Please wait and try again later.",
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        update(owner_recovery_codes)
        .where(
            owner_recovery_codes.c.user_id == current_user.id,
            owner_recovery_codes.c.code_hash == code_hash,
            owner_recovery_codes.c.used_at.is_(None),
        )
        .values(used_at=now_iso)
    )
    if cur.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recovery code is invalid or has already been used.",
        )
    record_owner_audit(
        conn,
        actor_user_id=current_user.id,
        action="owner.recovery_code.consumed",
        target_type="user",
        target_id=str(current_user.id),
    )
    conn.commit()
    return {"message": "Recovery code accepted and invalidated."}


def create_email_verification_token(conn: Connection, user_id: int) -> str:
    """Create and persist a hashed email-verification token (never logs raw token)."""
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=EMAIL_VERIFY_TTL_HOURS)
    conn.execute(
        insert(email_verification_tokens).values(
            user_id=user_id,
            token_hash=_hash_secret_value(raw_token),
            expires_at=expires.isoformat(),
            used_at=None,
            created_at=now.isoformat(),
        )
    )
    return raw_token


@router.post("/email/request-verification")
def request_email_verification(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Generate a verification token and deliver it via the configured email provider."""
    try:
        provider = get_email_provider()
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    _enforce_rate_limit(
        _email_verify_request_limiter,
        current_user.id,
        "Too many email verification requests. Please wait and try again later.",
    )

    raw_token = create_email_verification_token(conn, current_user.id)
    conn.commit()
    try:
        provider.send_verification(
            to_email=current_user.email,
            verification_token=raw_token,
        )
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to deliver verification email. Please try again later.",
        ) from exc
    return {"message": "Verification email sent."}


@router.post("/email/confirm")
def confirm_email_verification(
    payload: EmailVerifyConfirmRequest,
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Verify a single-use email token without allowing role escalation."""
    now_iso = datetime.now(timezone.utc).isoformat()
    token_hash = _hash_secret_value(payload.token)
    row = (
        conn.execute(
            select(
                email_verification_tokens.c.id,
                email_verification_tokens.c.user_id,
            ).where(
                email_verification_tokens.c.token_hash == token_hash,
                email_verification_tokens.c.used_at.is_(None),
                email_verification_tokens.c.expires_at > now_iso,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token is invalid or expired.",
        )

    conn.execute(
        update(email_verification_tokens)
        .where(email_verification_tokens.c.id == row["id"])
        .values(used_at=now_iso)
    )
    conn.execute(
        update(users)
        .where(users.c.id == row["user_id"])
        .values(email_verified=1)
    )
    record_owner_audit(
        conn,
        actor_user_id=int(row["user_id"]),
        action="user.email_verified",
        target_type="user",
        target_id=str(row["user_id"]),
    )
    conn.commit()
    return {"message": "Email verified successfully."}


@router.get("/overview", response_model=OwnerOverviewResponse)
def get_owner_overview(
    _owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> OwnerOverviewResponse:
    """Return real aggregate platform counts (sole owner with verified email & MFA only)."""
    now_iso = datetime.now(timezone.utc).isoformat()

    def _count(table) -> int:
        return int(conn.execute(select(func.count()).select_from(table)).scalar_one())

    verified_users = int(
        conn.execute(
            select(func.count()).select_from(users).where(users.c.email_verified == 1)
        ).scalar_one()
    )
    active_sessions = int(
        conn.execute(
            select(func.count()).select_from(sessions).where(sessions.c.expires_at > now_iso)
        ).scalar_one()
    )

    return OwnerOverviewResponse(
        total_users=_count(users),
        verified_users=verified_users,
        active_sessions=active_sessions,
        saved_repositories=_count(saved_repositories),
        bookmarked_issues=_count(bookmarked_issues),
        suggestion_sessions=_count(suggestion_sessions),
        code_suggestions=_count(code_suggestions),
        contribution_preparations=_count(contribution_preparations),
        pr_preparations=_count(pr_preparations),
        ai_mentor_enabled=bool(AI_MENTOR_ENABLED),
        app_env=APP_ENV,
        email_provider=EMAIL_PROVIDER,
    )


@router.get("/users", response_model=OwnerUsersResponse)
def list_owner_users(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    role: str | None = Query(default=None, pattern="^(user|admin|owner)$"),
    search: str | None = Query(default=None, max_length=100),
    _owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> OwnerUsersResponse:
    """Return a paginated, read-only user directory without secrets or password hashes."""
    now_iso = datetime.now(timezone.utc).isoformat()
    conditions = []
    if role:
        conditions.append(users.c.role == role)
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(users.c.email).like(needle),
                func.lower(users.c.full_name).like(needle),
            )
        )

    count_stmt = select(func.count()).select_from(users)
    data_stmt = (
        select(
            users.c.id,
            users.c.full_name,
            users.c.email,
            users.c.role,
            users.c.email_verified,
            users.c.mfa_enabled,
            users.c.created_at,
        )
        .order_by(users.c.id.asc())
        .limit(limit)
        .offset(offset)
    )
    if conditions:
        count_stmt = count_stmt.where(*conditions)
        data_stmt = data_stmt.where(*conditions)

    total = int(conn.execute(count_stmt).scalar_one())
    rows = conn.execute(data_stmt).mappings().all()

    user_ids = [int(r["id"]) for r in rows]
    session_counts: dict[int, int] = {}
    if user_ids:
        sc_rows = (
            conn.execute(
                select(sessions.c.user_id, func.count().label("cnt"))
                .where(sessions.c.user_id.in_(user_ids), sessions.c.expires_at > now_iso)
                .group_by(sessions.c.user_id)
            )
            .mappings()
            .all()
        )
        session_counts = {int(sr["user_id"]): int(sr["cnt"]) for sr in sc_rows}

    return OwnerUsersResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            OwnerUserDirectoryEntry(
                id=int(r["id"]),
                full_name=r["full_name"],
                email=r["email"],
                role=str(r["role"]),
                email_verified=bool(r["email_verified"]),
                mfa_enabled=bool(r["mfa_enabled"]),
                active_sessions=session_counts.get(int(r["id"]), 0),
                created_at=r["created_at"],
            )
            for r in rows
        ],
    )


@router.post("/users/{user_id}/revoke-sessions", response_model=RevokeSessionsResponse)
def revoke_user_sessions(
    user_id: int,
    owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> RevokeSessionsResponse:
    """Revoke all active sessions for a user without altering roles or deleting accounts."""
    if user_id < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid user ID.",
        )

    target = conn.execute(select(users.c.id).where(users.c.id == user_id)).first()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    cur = conn.execute(delete(sessions).where(sessions.c.user_id == user_id))
    revoked = int(cur.rowcount or 0)
    record_owner_audit(
        conn,
        actor_user_id=owner.id,
        action="owner.user.sessions_revoked",
        target_type="user",
        target_id=str(user_id),
        metadata={"revoked_sessions": revoked},
    )
    conn.commit()
    return RevokeSessionsResponse(user_id=user_id, revoked_sessions=revoked)


@router.get("/audit-logs", response_model=list[AuditLogEntry])
def list_owner_audit_logs(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None, max_length=120),
    actor_user_id: int | None = Query(default=None, ge=1),
    _owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> list[AuditLogEntry]:
    """Return immutable owner audit log entries with pagination and filtering."""
    stmt = select(owner_audit_logs)
    if action and action.strip():
        stmt = stmt.where(owner_audit_logs.c.action == action.strip())
    if actor_user_id is not None:
        stmt = stmt.where(owner_audit_logs.c.actor_user_id == actor_user_id)

    rows = (
        conn.execute(
            stmt.order_by(owner_audit_logs.c.created_at.desc(), owner_audit_logs.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        .mappings()
        .all()
    )
    return [
        AuditLogEntry(
            id=int(r["id"]),
            actor_user_id=r["actor_user_id"],
            action=r["action"],
            target_type=r["target_type"],
            target_id=r["target_id"],
            metadata_json=r["metadata_json"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Owner-only Invitation Code Management
# ---------------------------------------------------------------------------

_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generate_invitation_code() -> str:
    groups = [
        "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(4))
        for _ in range(3)
    ]
    return "FPR-" + "-".join(groups)


def _invitation_status(row: Any, now_iso: str) -> str:
    if row["revoked_at"] is not None:
        return "revoked"
    if row["expires_at"] is not None and str(row["expires_at"]) <= now_iso:
        return "expired"
    if int(row["uses_count"]) >= int(row["max_uses"]):
        return "exhausted"
    return "active"


class CreateInvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_uses: int = Field(default=1, ge=1, le=1000)
    expires_at: str | None = Field(default=None, max_length=64)


class InvitationCodeEntry(BaseModel):
    id: int
    max_uses: int
    uses_count: int
    expires_at: str | None = None
    revoked_at: str | None = None
    status: str
    created_at: str


class InvitationCreatedResponse(InvitationCodeEntry):
    """Creation response: the only time the raw code is ever returned."""

    code: str


def _row_to_invitation_entry(row: Any, now_iso: str) -> InvitationCodeEntry:
    return InvitationCodeEntry(
        id=int(row["id"]),
        max_uses=int(row["max_uses"]),
        uses_count=int(row["uses_count"]),
        expires_at=row["expires_at"],
        revoked_at=row["revoked_at"],
        status=_invitation_status(row, now_iso),
        created_at=str(row["created_at"]),
    )


@router.get("/invitations", response_model=list[InvitationCodeEntry])
def list_owner_invitations(
    _owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> list[InvitationCodeEntry]:
    """List all owner-managed invitation codes with usage, expiry, and status."""
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = (
        conn.execute(
            select(invitation_codes).order_by(
                invitation_codes.c.created_at.desc(),
                invitation_codes.c.id.desc(),
            )
        )
        .mappings()
        .all()
    )
    return [_row_to_invitation_entry(r, now_iso) for r in rows]


@router.post(
    "/invitations",
    response_model=InvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_owner_invitation(
    payload: CreateInvitationRequest,
    response: Response,
    owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> InvitationCreatedResponse:
    """Generate a new beta invitation code with a usage limit and optional expiry."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    expires_iso: str | None = None

    if payload.expires_at and payload.expires_at.strip():
        raw_exp = payload.expires_at.strip()
        try:
            parsed_exp = datetime.fromisoformat(raw_exp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid expiration timestamp.",
            ) from exc
        if parsed_exp.tzinfo is None:
            parsed_exp = parsed_exp.replace(tzinfo=timezone.utc)
        else:
            parsed_exp = parsed_exp.astimezone(timezone.utc)
        if parsed_exp <= now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Expiration must be in the future.",
            )
        expires_iso = parsed_exp.isoformat()

    code = _generate_invitation_code()
    result = conn.execute(
        insert(invitation_codes).values(
            code_hash=hash_invitation_code(code),
            max_uses=payload.max_uses,
            uses_count=0,
            expires_at=expires_iso,
            revoked_at=None,
            created_by_user_id=owner.id,
            created_at=now_iso,
        )
    )
    invitation_id = int(result.inserted_primary_key[0])
    record_owner_audit(
        conn,
        actor_user_id=owner.id,
        action="owner.invitation.created",
        target_type="invitation_code",
        target_id=str(invitation_id),
        metadata={"max_uses": payload.max_uses, "has_expiry": expires_iso is not None},
    )
    conn.commit()
    row = (
        conn.execute(select(invitation_codes).where(invitation_codes.c.id == invitation_id))
        .mappings()
        .first()
    )
    response.headers["Cache-Control"] = "no-store"
    entry = _row_to_invitation_entry(row, now_iso)
    return InvitationCreatedResponse(**entry.model_dump(), code=code)


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationCodeEntry)
def revoke_owner_invitation(
    invitation_id: int,
    owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> InvitationCodeEntry:
    """Revoke an invitation code so it can no longer be used for registration."""
    if invitation_id < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid invitation ID.",
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    row = (
        conn.execute(select(invitation_codes).where(invitation_codes.c.id == invitation_id))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation code not found.",
        )

    if row["revoked_at"] is None:
        conn.execute(
            update(invitation_codes)
            .where(invitation_codes.c.id == invitation_id)
            .values(revoked_at=now_iso)
        )
        record_owner_audit(
            conn,
            actor_user_id=owner.id,
            action="owner.invitation.revoked",
            target_type="invitation_code",
            target_id=str(invitation_id),
        )
        conn.commit()
        row = (
            conn.execute(select(invitation_codes).where(invitation_codes.c.id == invitation_id))
            .mappings()
            .first()
        )

    return _row_to_invitation_entry(row, now_iso)
