"""Tests for Phase 10.2 sole-owner authority, singleton constraint, and audit logs."""

from __future__ import annotations

import unittest

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from backend import database
from backend.auth import UserPublic, require_admin_or_owner, require_owner
from backend.bootstrap_owner import OwnerBootstrapError, bootstrap_owner
from backend.main import app


class Phase102OwnerAuthorityTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.client = TestClient(app)

    def test_public_signup_always_creates_user_and_rejects_role_injection(self) -> None:
        bad = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Attacker",
                "email": "attacker@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
                "role": "owner",
            },
        )
        self.assertEqual(bad.status_code, 422)

        ok = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Normal User",
                "email": "normal@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        )
        self.assertEqual(ok.status_code, 201)
        data = ok.json()
        self.assertEqual(data["role"], "user")
        self.assertFalse(data["email_verified"])
        self.assertFalse(data["mfa_enabled"])
        self.assertNotIn("mfa_secret", data)

    def test_bootstrap_creates_single_owner_with_audit_and_blocks_second(self) -> None:
        token = "a" * 32
        with self.assertRaises(OwnerBootstrapError):
            bootstrap_owner(
                email="owner@example.com",
                full_name="Owner",
                password="StrongPassword123!",
                provided_token="wrong-token",
                expected_token=token,
            )

        owner_id = bootstrap_owner(
            email="owner@example.com",
            full_name="Owner",
            password="StrongPassword123!",
            provided_token=token,
            expected_token=token,
        )
        self.assertGreater(owner_id, 0)

        # Second bootstrap fails
        with self.assertRaises(OwnerBootstrapError):
            bootstrap_owner(
                email="owner2@example.com",
                full_name="Owner 2",
                password="StrongPassword123!",
                provided_token=token,
                expected_token=token,
            )

        # DB-level singleton partial unique index blocks raw second owner insert
        with database.get_engine().connect() as conn:
            with self.assertRaises(IntegrityError):
                conn.execute(
                    insert(database.users).values(
                        full_name="Rogue",
                        email="rogue@example.com",
                        password_hash="h",
                        terms_accepted=1,
                        role="owner",
                        created_at="2026-12-26T00:00:00Z",
                    )
                )
            conn.rollback()

            logs = conn.execute(select(database.owner_audit_logs)).mappings().all()
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0]["action"], "owner.bootstrap")
            self.assertNotIn(token, logs[0]["metadata_json"])

    def test_require_owner_enforces_role_verified_email_and_mfa(self) -> None:
        regular = UserPublic(id=1, full_name="U", email="u@e.com", role="user", email_verified=True, mfa_enabled=True, created_at="now")
        admin = UserPublic(id=2, full_name="A", email="a@e.com", role="admin", email_verified=True, mfa_enabled=True, created_at="now")
        owner_no_mfa = UserPublic(id=3, full_name="O", email="o@e.com", role="owner", email_verified=True, mfa_enabled=False, created_at="now")
        owner_unverified = UserPublic(id=4, full_name="O", email="o@e.com", role="owner", email_verified=False, mfa_enabled=True, created_at="now")
        owner_ok = UserPublic(id=5, full_name="O", email="o@e.com", role="owner", email_verified=True, mfa_enabled=True, created_at="now")

        for blocked in (regular, admin, owner_no_mfa, owner_unverified):
            with self.assertRaises(HTTPException) as ctx:
                require_owner(blocked)
            self.assertEqual(ctx.exception.status_code, 403)

        self.assertEqual(require_owner(owner_ok).id, 5)
        self.assertEqual(require_admin_or_owner(admin).id, 2)
        with self.assertRaises(HTTPException):
            require_admin_or_owner(regular)


if __name__ == "__main__":
    unittest.main()
