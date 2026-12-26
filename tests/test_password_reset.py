"""Security tests for Forgot Password & Secure Password Reset workflow.

Zero live emails, GitHub, Gemini, or R2 calls are made.
"""

from __future__ import annotations

import threading
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from backend import auth, database, owner_router
from backend.bootstrap_owner import bootstrap_owner
from backend.main import app
from backend.owner_router import (
    EmailDeliveryError,
    EmailVerificationProvider,
    ResendEmailVerificationProvider,
)


class _CapturingEmailProvider(EmailVerificationProvider):
    """Test double that records sent password reset URLs without sending real email."""

    def __init__(self, *, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.sent_resets: list[dict[str, object]] = []

    def send_verification(self, *, to_email: str, verification_token: str) -> None:
        return None

    def send_password_reset(self, *, to_email: str, reset_url: str, expires_minutes: int) -> None:
        if self.should_fail:
            raise EmailDeliveryError("Simulated email delivery failure.")
        self.sent_resets.append(
            {
                "to_email": to_email,
                "reset_url": reset_url,
                "expires_minutes": expires_minutes,
            }
        )


def _extract_token(reset_url: str) -> str:
    parsed = urlparse(reset_url)
    return parse_qs(parsed.query)["token"][0]


class PasswordResetSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        auth.reset_password_reset_rate_limits()
        self.email_provider = _CapturingEmailProvider()
        owner_router._email_provider = self.email_provider
        self.client = TestClient(app)

    def tearDown(self) -> None:
        owner_router._email_provider = None
        auth.reset_password_reset_rate_limits()

    def _register(self, email: str = "alice@example.com", password: str = "OldPass123") -> int:
        res = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Alice Tester",
                "email": email,
                "password": password,
                "confirm_password": password,
                "terms_accepted": True,
            },
        )
        self.assertEqual(res.status_code, 201)
        return int(res.json()["id"])

    def test_existing_and_unknown_email_return_identical_neutral_response(self) -> None:
        self._register("known@example.com")

        res_known = self.client.post("/api/auth/forgot-password", json={"email": "known@example.com"})
        res_unknown = self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

        self.assertEqual(res_known.status_code, 200)
        self.assertEqual(res_unknown.status_code, 200)
        self.assertEqual(res_known.json(), res_unknown.json())
        self.assertEqual(len(self.email_provider.sent_resets), 1)
        self.assertEqual(self.email_provider.sent_resets[0]["to_email"], "known@example.com")

        # Raw token must never appear in the API response or plaintext DB row
        raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))
        self.assertNotIn(raw_token, res_known.text)
        with database.get_engine().connect() as conn:
            row = conn.execute(select(database.password_reset_tokens)).mappings().one()
        self.assertNotEqual(row["token_hash"], raw_token)
        self.assertEqual(row["token_hash"], auth._hash_session_token(raw_token))

    def test_successful_reset_updates_password_and_invalidates_all_sessions(self) -> None:
        self._register("alice@example.com", password="OldPassword1")
        # Create a second active session for the same user
        second_client = TestClient(app)
        self.assertEqual(
            second_client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "OldPassword1"},
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(second_client.get("/api/auth/me").status_code, 200)

        forgot = self.client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
        self.assertEqual(forgot.status_code, 200)
        raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))

        reset_res = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "NewPassword2",
                "confirm_password": "NewPassword2",
            },
        )
        self.assertEqual(reset_res.status_code, 200)

        # Both existing sessions must be invalidated immediately
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(second_client.get("/api/auth/me").status_code, 401)

        # Old password rejected, new password accepted
        self.assertEqual(
            self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "OldPassword1"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "NewPassword2"},
            ).status_code,
            200,
        )

    def test_reused_expired_and_invalid_tokens_are_rejected(self) -> None:
        uid = self._register("bob@example.com", password="OldPassword1")

        # Invalid token
        bad = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": "not-a-valid-token-value-12345",
                "password": "NewPassword2",
                "confirm_password": "NewPassword2",
            },
        )
        self.assertEqual(bad.status_code, 400)

        # Expired token inserted directly
        expired_raw = "expired_token_" + ("x" * 24)
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        with database.get_engine().begin() as conn:
            conn.execute(
                insert(database.password_reset_tokens).values(
                    user_id=uid,
                    token_hash=auth._hash_session_token(expired_raw),
                    expires_at=past,
                    created_at=past,
                )
            )
        exp = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": expired_raw,
                "password": "NewPassword2",
                "confirm_password": "NewPassword2",
            },
        )
        self.assertEqual(exp.status_code, 400)

        # Valid token works once, then fails on reuse
        self.client.post("/api/auth/forgot-password", json={"email": "bob@example.com"})
        raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))
        first = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "NewPassword2",
                "confirm_password": "NewPassword2",
            },
        )
        self.assertEqual(first.status_code, 200)
        reused = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "AnotherPassword3",
                "confirm_password": "AnotherPassword3",
            },
        )
        self.assertEqual(reused.status_code, 400)

    def test_password_validation_and_mismatch(self) -> None:
        self._register("val@example.com")
        self.client.post("/api/auth/forgot-password", json={"email": "val@example.com"})
        raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))

        # Missing digit
        weak = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "OnlyLettersHere",
                "confirm_password": "OnlyLettersHere",
            },
        )
        self.assertEqual(weak.status_code, 422)

        # Mismatched confirmation
        mismatch = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "ValidPassword1",
                "confirm_password": "ValidPassword2",
            },
        )
        self.assertEqual(mismatch.status_code, 400)

    def test_rate_limiting_blocks_excessive_requests(self) -> None:
        self._register("rl@example.com")
        for _ in range(auth.FORGOT_PASSWORD_EMAIL_LIMIT):
            r = self.client.post("/api/auth/forgot-password", json={"email": "rl@example.com"})
            self.assertEqual(r.status_code, 200)

        blocked_email = self.client.post("/api/auth/forgot-password", json={"email": "rl@example.com"})
        self.assertEqual(blocked_email.status_code, 429)

        auth.reset_password_reset_rate_limits()
        for i in range(auth.FORGOT_PASSWORD_IP_LIMIT):
            r = self.client.post(
                "/api/auth/forgot-password",
                json={"email": f"u{i}@example.com"},
            )
            self.assertEqual(r.status_code, 200)
        blocked_ip = self.client.post(
            "/api/auth/forgot-password",
            json={"email": "extra@example.com"},
        )
        self.assertEqual(blocked_ip.status_code, 429)

        auth.reset_password_reset_rate_limits()
        for _ in range(auth.RESET_PASSWORD_IP_LIMIT):
            r = self.client.post(
                "/api/auth/reset-password",
                json={
                    "token": "bad_token_" + ("z" * 20),
                    "password": "NewPassword2",
                    "confirm_password": "NewPassword2",
                },
            )
            self.assertEqual(r.status_code, 400)
        blocked_reset = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": "bad_token_" + ("z" * 20),
                "password": "NewPassword2",
                "confirm_password": "NewPassword2",
            },
        )
        self.assertEqual(blocked_reset.status_code, 429)

    def test_mfa_and_owner_role_are_preserved_after_password_reset(self) -> None:
        token = "d" * 32
        owner_id = bootstrap_owner(
            email="owner_reset@example.com",
            full_name="Owner Reset",
            password="OwnerOldPassword1!",
            provided_token=token,
            expected_token=token,
        )
        with database.get_engine().begin() as conn:
            conn.execute(
                database.users.update()
                .where(database.users.c.id == owner_id)
                .values(email_verified=1, mfa_enabled=1, mfa_secret="KEEP_THIS_MFA_SECRET")
            )

        self.client.post("/api/auth/forgot-password", json={"email": "owner_reset@example.com"})
        raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))
        res = self.client.post(
            "/api/auth/reset-password",
            json={
                "token": raw_token,
                "password": "OwnerNewPassword2!",
                "confirm_password": "OwnerNewPassword2!",
            },
        )
        self.assertEqual(res.status_code, 200)

        with database.get_engine().connect() as conn:
            owner_row = (
                conn.execute(select(database.users).where(database.users.c.id == owner_id))
                .mappings()
                .one()
            )
            audit_actions = {
                r["action"]
                for r in conn.execute(select(database.owner_audit_logs.c.action)).mappings().all()
            }

        self.assertEqual(owner_row["role"], "owner")
        self.assertEqual(owner_row["email_verified"], 1)
        self.assertEqual(owner_row["mfa_enabled"], 1)
        self.assertEqual(owner_row["mfa_secret"], "KEEP_THIS_MFA_SECRET")
        self.assertIn("owner.password_reset", audit_actions)

    def test_email_delivery_failure_returns_503_and_removes_token(self) -> None:
        self._register("fail@example.com")
        owner_router._email_provider = _CapturingEmailProvider(should_fail=True)

        res = self.client.post("/api/auth/forgot-password", json={"email": "fail@example.com"})
        self.assertEqual(res.status_code, 503)

        with database.get_engine().connect() as conn:
            rows = conn.execute(select(database.password_reset_tokens)).all()
        self.assertEqual(len(rows), 0)

    def test_concurrent_token_use_allows_exactly_one_success(self) -> None:
        import os
        import tempfile
        from pathlib import Path

        from sqlalchemy import create_engine, event

        # Use a disposable file-backed SQLite database so each concurrent thread
        # gets its own independent DBAPI connection (unlike in-memory StaticPool).
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "concurrent_reset_test.db"
            db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
            concurrent_engine = create_engine(
                db_url,
                future=True,
                connect_args={"check_same_thread": False, "timeout": 10},
            )

            @event.listens_for(concurrent_engine, "connect")
            def _enable_fk(dbapi_conn, _record) -> None:
                cur = dbapi_conn.cursor()
                try:
                    cur.execute("PRAGMA foreign_keys = ON;")
                    cur.execute("PRAGMA busy_timeout = 10000;")
                finally:
                    cur.close()

            database.metadata.create_all(concurrent_engine)
            old_engine = database._engine
            database._engine = concurrent_engine
            try:
                self._register("race@example.com", password="OldPassword1")
                self.client.post("/api/auth/forgot-password", json={"email": "race@example.com"})
                raw_token = _extract_token(str(self.email_provider.sent_resets[0]["reset_url"]))

                statuses: list[int] = []
                lock = threading.Lock()
                barrier = threading.Barrier(2)

                def worker(new_password: str) -> None:
                    local_client = TestClient(app)
                    barrier.wait()
                    r = local_client.post(
                        "/api/auth/reset-password",
                        json={
                            "token": raw_token,
                            "password": new_password,
                            "confirm_password": new_password,
                        },
                    )
                    with lock:
                        statuses.append(r.status_code)

                t1 = threading.Thread(target=worker, args=("RacePass111",))
                t2 = threading.Thread(target=worker, args=("RacePass222",))
                t1.start()
                t2.start()
                t1.join()
                t2.join()

                self.assertEqual(sorted(statuses), [200, 400])
            finally:
                database._engine = old_engine
                concurrent_engine.dispose()
                if os.path.exists(db_path):
                    try:
                        db_path.unlink()
                    except OSError:
                        pass

    def test_resend_provider_send_password_reset_mocked(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json={"id": "msg_123"})

        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        provider = ResendEmailVerificationProvider(
            api_key="re_mock_key",
            from_email="no-reply@firstpr.dev",
            verify_url_base="https://app.firstpr.dev/verify-email",
            client=mock_client,
        )
        provider.send_password_reset(
            to_email="user@example.com",
            reset_url="https://app.firstpr.dev/reset-password?token=abc123",
            expires_minutes=30,
        )
        self.assertEqual(len(captured), 1)
        self.assertEqual(str(captured[0].url), "https://api.resend.com/emails")
        self.assertIn(b"reset-password?token=abc123", captured[0].content)
        self.assertIn(b"30 minutes", captured[0].content)


if __name__ == "__main__":
    unittest.main()
