"""CLI-only one-time sole-owner bootstrap script.

Must never be exposed as an HTTP endpoint. Requires a one-time secret token
supplied via OWNER_BOOTSTRAP_TOKEN, verifies it in constant time, refuses to
run if an owner already exists, hashes credentials with Argon2id, and records
an immutable owner.bootstrap audit event. Never logs bootstrap secrets.
"""

from __future__ import annotations

import hmac
import os
from datetime import datetime, timezone

from argon2 import PasswordHasher
from sqlalchemy import insert, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from backend.auth import record_owner_audit
from backend.database import get_engine, users

_hasher = PasswordHasher()


class OwnerBootstrapError(RuntimeError):
    """Raised when one-time owner bootstrap fails a security precondition."""


def bootstrap_owner(
    *,
    email: str,
    full_name: str,
    password: str,
    provided_token: str,
    expected_token: str,
    engine: Engine | None = None,
) -> int:
    """Create the single owner account once, atomically, with an audit log entry."""
    clean_expected = (expected_token or "").strip()
    clean_provided = (provided_token or "").strip()
    if len(clean_expected) < 24:
        raise OwnerBootstrapError("OWNER_BOOTSTRAP_TOKEN must be at least 24 characters.")
    if not clean_provided or not hmac.compare_digest(clean_provided, clean_expected):
        raise OwnerBootstrapError("Invalid owner bootstrap token.")

    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise OwnerBootstrapError("Valid owner email is required.")
    if len(password) < 12:
        raise OwnerBootstrapError("Owner password must be at least 12 characters.")

    eng = engine or get_engine()
    with eng.connect() as conn:
        existing_owner = conn.execute(
            select(users.c.id).where(users.c.role == "owner")
        ).first()
        if existing_owner is not None:
            raise OwnerBootstrapError("Owner account already exists. Bootstrap refused.")

        password_hash = _hasher.hash(password)
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            res = conn.execute(
                insert(users).values(
                    full_name=full_name.strip(),
                    email=clean_email,
                    password_hash=password_hash,
                    terms_accepted=1,
                    role="owner",
                    email_verified=0,
                    mfa_enabled=0,
                    created_at=now_iso,
                )
            )
            owner_id = int(res.inserted_primary_key[0])
            record_owner_audit(
                conn,
                actor_user_id=owner_id,
                action="owner.bootstrap",
                target_type="user",
                target_id=str(owner_id),
                metadata={"method": "cli_one_time_token"},
            )
            conn.commit()
            return owner_id
        except IntegrityError as exc:
            conn.rollback()
            raise OwnerBootstrapError(
                "Owner bootstrap aborted due to uniqueness constraint."
            ) from exc


if __name__ == "__main__":
    uid = bootstrap_owner(
        email=os.getenv("OWNER_BOOTSTRAP_EMAIL", ""),
        full_name=os.getenv("OWNER_BOOTSTRAP_NAME", "FirstPR Owner"),
        password=os.getenv("OWNER_BOOTSTRAP_PASSWORD", ""),
        provided_token=os.getenv("OWNER_BOOTSTRAP_PROVIDED_TOKEN", ""),
        expected_token=os.getenv("OWNER_BOOTSTRAP_TOKEN", ""),
    )
    print(f"Owner account bootstrapped (id={uid}). Remove OWNER_BOOTSTRAP_TOKEN immediately.")
