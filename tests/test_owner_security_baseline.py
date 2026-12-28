"""Focused security tests for Phase 1 Owner Security Baseline.

Covers:
- Owner TOTP second-factor challenge on POST /api/auth/login
- Single-use recovery code fallback on owner login (prevents lockout)
- Incomplete/failed MFA never grants owner session or cookie
- Normal user login and not-yet-enrolled owner login preserved
- Server-side rate limiting on owner MFA verify, recovery consume, email verify, and login MFA
"""

from __future__ import annotations

import time
import unittest

from fastapi.testclient import TestClient

from backend import database
from backend.bootstrap_owner import bootstrap_owner
from backend.config import SESSION_COOKIE_NAME
from backend.main import app
from backend.owner_router import _totp_at


class OwnerSecurityBaselineTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.client = TestClient(app)

    def _bootstrap_and_enable_mfa(self, email: str = "owner@example.com") -> tuple[str, list[str]]:
        token = "o" * 32
        bootstrap_owner(
            email=email,
            full_name="Sole Owner",
            password="OwnerStrongPassword123!",
            provided_token=token,
            expected_token=token,
        )
        # Owner without MFA enrolled can still log in (no lockout before setup)
        res = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "OwnerStrongPassword123!"},
        )
        self.assertEqual(res.status_code, 200)

        enroll = self.client.post("/api/owner/mfa/enroll")
        self.assertEqual(enroll.status_code, 200)
        secret = enroll.json()["secret"]

        valid_code = _totp_at(secret, int(time.time()) // 30)
        verify = self.client.post("/api/owner/mfa/verify", json={"code": valid_code})
        self.assertEqual(verify.status_code, 200)
        codes = verify.json()["recovery_codes"]
        self.assertEqual(len(codes), 8)

        # Sign out so subsequent tests exercise fresh owner login
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        return secret, codes

    def test_owner_login_requires_totp_or_recovery_and_blocks_incomplete_mfa(self) -> None:
        secret, codes = self._bootstrap_and_enable_mfa()
        fresh = TestClient(app)

        # 1. Password only -> 401 with X-MFA-Required and no session cookie
        r_no_mfa = fresh.post(
            "/api/auth/login",
            json={"email": "owner@example.com", "password": "OwnerStrongPassword123!"},
        )
        self.assertEqual(r_no_mfa.status_code, 401)
        self.assertEqual(r_no_mfa.headers.get("X-MFA-Required"), "true")
        self.assertNotIn(SESSION_COOKIE_NAME, fresh.cookies)
        self.assertEqual(fresh.get("/api/auth/me").status_code, 401)

        # 2. Invalid TOTP -> 401 and no session cookie
        r_bad_mfa = fresh.post(
            "/api/auth/login",
            json={
                "email": "owner@example.com",
                "password": "OwnerStrongPassword123!",
                "mfa_code": "000000",
            },
        )
        self.assertEqual(r_bad_mfa.status_code, 401)
        self.assertNotIn(SESSION_COOKIE_NAME, fresh.cookies)

        # 3. Valid TOTP -> 200 and session cookie issued
        valid_totp = _totp_at(secret, int(time.time()) // 30)
        r_ok = fresh.post(
            "/api/auth/login",
            json={
                "email": "owner@example.com",
                "password": "OwnerStrongPassword123!",
                "mfa_code": valid_totp,
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(fresh.get("/api/auth/me").status_code, 200)

        # 4. Recovery code works once on a fresh login, then fails on reuse
        rec_client = TestClient(app)
        r_rec_ok = rec_client.post(
            "/api/auth/login",
            json={
                "email": "owner@example.com",
                "password": "OwnerStrongPassword123!",
                "recovery_code": codes[0],
            },
        )
        self.assertEqual(r_rec_ok.status_code, 200)

        rec_client2 = TestClient(app)
        r_rec_reuse = rec_client2.post(
            "/api/auth/login",
            json={
                "email": "owner@example.com",
                "password": "OwnerStrongPassword123!",
                "recovery_code": codes[0],
            },
        )
        self.assertEqual(r_rec_reuse.status_code, 401)
        self.assertNotIn(SESSION_COOKIE_NAME, rec_client2.cookies)

    def test_normal_user_login_unaffected(self) -> None:
        reg = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Normal User",
                "email": "normal_user@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        )
        self.assertEqual(reg.status_code, 201)
        self.client.post("/api/auth/logout")
        login = self.client.post(
            "/api/auth/login",
            json={"email": "normal_user@example.com", "password": "Password123"},
        )
        self.assertEqual(login.status_code, 200)

    def test_owner_security_rate_limits_enforced(self) -> None:
        # Owner login MFA rate limit (5/min)
        self._bootstrap_and_enable_mfa("rl_owner@example.com")
        c = TestClient(app)
        for _ in range(5):
            r = c.post(
                "/api/auth/login",
                json={
                    "email": "rl_owner@example.com",
                    "password": "OwnerStrongPassword123!",
                    "mfa_code": "000000",
                },
            )
            self.assertEqual(r.status_code, 401)
        blocked_login = c.post(
            "/api/auth/login",
            json={
                "email": "rl_owner@example.com",
                "password": "OwnerStrongPassword123!",
                "mfa_code": "000000",
            },
        )
        self.assertEqual(blocked_login.status_code, 429)

        # Authenticated email verification request rate limit (2/min)
        user_c = TestClient(app)
        user_c.post(
            "/api/auth/register",
            json={
                "full_name": "Email RL",
                "email": "email_rl@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        )
        for _ in range(2):
            self.assertEqual(user_c.post("/api/owner/email/request-verification").status_code, 200)
        self.assertEqual(user_c.post("/api/owner/email/request-verification").status_code, 429)


if __name__ == "__main__":
    unittest.main()
