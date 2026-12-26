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
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Connection

from backend.auth import UserPublic, get_current_user, record_owner_audit, require_owner
from backend.config import (
    APP_ENV,
    EMAIL_FROM,
    EMAIL_PROVIDER,
    EMAIL_VERIFY_URL_BASE,
    RESEND_API_KEY,
    SECRET_KEY,
)
from backend.database import (
    email_verification_tokens,
    get_db,
    owner_audit_logs,
    owner_recovery_codes,
    users,
)

router = APIRouter(prefix="/api/owner", tags=["Owner Security"])

TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
RECOVERY_CODE_COUNT = 8
EMAIL_VERIFY_TTL_HOURS = 24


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
EMAIL_REQUEST_TIMEOUT = 10.0


class EmailDeliveryError(RuntimeError):
    """Raised when the transactional email provider fails to send a message."""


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
            verify_link = f"{self._verify_url_base}?token={verification_token}"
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
    if APP_ENV in {"staging", "production"}:
        raise EmailDeliveryError(
            "A real email verification provider (EMAIL_PROVIDER=resend) is required in staging and production."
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

    code_hash = _hash_secret_value(payload.code.upper())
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


@router.get("/audit-logs", response_model=list[AuditLogEntry])
def list_owner_audit_logs(
    _owner: UserPublic = Depends(require_owner),
    conn: Connection = Depends(get_db),
) -> list[AuditLogEntry]:
    """Return immutable owner audit log entries (sole owner with verified email & MFA only)."""
    rows = (
        conn.execute(
            select(owner_audit_logs)
            .order_by(owner_audit_logs.c.created_at.desc(), owner_audit_logs.c.id.desc())
            .limit(100)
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
