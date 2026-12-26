"""Final hardening tests: MFA TOCTOU guard, cascaded object cleanup, and invite-only signup."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import insert

from backend import auth, database, owner_router
from backend.bootstrap_owner import bootstrap_owner
from backend.main import app
from backend.owner_router import (
    EmailDeliveryError,
    ResendEmailVerificationProvider,
    get_email_provider,
)
from backend.storage_service import InMemoryObjectStorage, reset_object_storage


class FinalHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.storage = InMemoryObjectStorage()
        reset_object_storage(self.storage)
        self.client = TestClient(app)

    def test_mfa_atomic_sql_guard_blocks_reenroll_even_if_flag_flipped(self) -> None:
        token = "c" * 32
        owner_id = bootstrap_owner(
            email="mfa_race@example.com",
            full_name="Race Owner",
            password="OwnerStrongPassword123!",
            provided_token=token,
            expected_token=token,
        )
        # Simulate MFA already enabled in DB while a stale UserPublic claims mfa_enabled=False
        with database.get_engine().begin() as conn:
            conn.execute(
                database.users.update()
                .where(database.users.c.id == owner_id)
                .values(mfa_enabled=1, mfa_secret="ACTIVE_SECRET")
            )

        from backend.auth import UserPublic
        from backend.owner_router import enroll_owner_mfa
        from fastapi import HTTPException

        stale_user = UserPublic(
            id=owner_id,
            full_name="Race Owner",
            email="mfa_race@example.com",
            role="owner",
            email_verified=True,
            mfa_enabled=False,
            created_at="2026-12-26T00:00:00Z",
        )
        with database.get_engine().connect() as conn:
            with self.assertRaises(HTTPException) as ctx:
                enroll_owner_mfa(current_user=stale_user, conn=conn)
        self.assertEqual(ctx.exception.status_code, 409)

        # Active MFA secret must remain intact
        with database.get_engine().connect() as conn:
            row = conn.execute(
                database.users.select().where(database.users.c.id == owner_id)
            ).mappings().one()
        self.assertEqual(row["mfa_enabled"], 1)
        self.assertEqual(row["mfa_secret"], "ACTIVE_SECRET")

    def test_cascaded_object_cleanup_respects_shared_and_cross_user_keys(self) -> None:
        user_a = TestClient(app)
        user_b = TestClient(app)
        for c, email in ((user_a, "ca@example.com"), (user_b, "cb@example.com")):
            self.assertEqual(
                c.post(
                    "/api/auth/register",
                    json={
                        "full_name": "User",
                        "email": email,
                        "password": "Password123",
                        "confirm_password": "Password123",
                        "terms_accepted": True,
                    },
                ).status_code,
                201,
            )
        uid_a = user_a.get("/api/auth/me").json()["id"]
        uid_b = user_b.get("/api/auth/me").json()["id"]

        sug_key = f"users/{uid_a}/suggestions/1/proposed.txt"
        prep_only_key = f"users/{uid_a}/contributions/1/app.py"
        shared_key = f"users/{uid_a}/contributions/1/shared.py"
        other_user_key = f"users/{uid_b}/contributions/99/secret.py"
        for k in (sug_key, prep_only_key, shared_key, other_user_key):
            self.storage.put(k, b"data")

        with database.get_engine().begin() as conn:
            s1 = int(
                conn.execute(
                    insert(database.suggestion_sessions).values(
                        user_id=uid_a, owner="o", repo="r", issue_number=1,
                        issue_title="T", issue_updated_at="2026-01-01",
                        base_ref="main", base_commit_sha="a" * 40,
                        overall_summary="S", limitations="L",
                        provider="gemini", model="mock", created_at="2026-01-01",
                    )
                ).inserted_primary_key[0]
            )
            s2 = int(
                conn.execute(
                    insert(database.suggestion_sessions).values(
                        user_id=uid_a, owner="o", repo="r", issue_number=2,
                        issue_title="T2", issue_updated_at="2026-01-01",
                        base_ref="main", base_commit_sha="a" * 40,
                        overall_summary="S", limitations="L",
                        provider="gemini", model="mock", created_at="2026-01-01",
                    )
                ).inserted_primary_key[0]
            )
            cs1 = int(
                conn.execute(
                    insert(database.code_suggestions).values(
                        session_id=s1, user_id=uid_a, file_path="a.py",
                        change_type="modify", proposed_content="x=1\n",
                        unified_diff="", explanation="E", rationale="R",
                        proposed_object_key=sug_key,
                        diff_object_key=other_user_key,  # cross-user guard test
                        status="approved", created_at="2026-01-01",
                    )
                ).inserted_primary_key[0]
            )
            cs2 = int(
                conn.execute(
                    insert(database.code_suggestions).values(
                        session_id=s2, user_id=uid_a, file_path="shared.py",
                        change_type="modify", proposed_content="x=1\n",
                        unified_diff="", explanation="E", rationale="R",
                        proposed_object_key=shared_key,
                        status="pending", created_at="2026-01-01",
                    )
                ).inserted_primary_key[0]
            )
            p1 = int(
                conn.execute(
                    insert(database.contribution_preparations).values(
                        user_id=uid_a, session_id=s1, owner="o", repo="r",
                        issue_number=1, issue_title="T", base_ref="main",
                        base_commit_sha="a" * 40, workspace_key="1" * 32,
                        workspace_status="cleaned", overall_status="prepared",
                        created_at="2026-01-01", updated_at="2026-01-01",
                    )
                ).inserted_primary_key[0]
            )
            conn.execute(
                insert(database.contribution_prepared_files).values(
                    preparation_id=p1, suggestion_id=cs1, user_id=uid_a,
                    file_path="app.py", change_type="modify",
                    approved_content_sha256="f" * 64, proposed_content="x=1\n",
                    unified_diff="", proposed_object_key=prep_only_key,
                    diff_object_key=shared_key,
                    created_at="2026-01-01",
                )
            )
            _ = cs2

        res = user_a.delete(f"/api/suggestions/sessions/{s1}")
        self.assertEqual(res.status_code, 200)

        # Unreferenced user_a keys removed; shared & other-user keys preserved
        self.assertFalse(self.storage.exists(sug_key))
        self.assertFalse(self.storage.exists(prep_only_key))
        self.assertTrue(self.storage.exists(shared_key))
        self.assertTrue(self.storage.exists(other_user_key))

    def test_invite_only_registration_gate(self) -> None:
        base_payload = {
            "full_name": "Beta Tester",
            "email": "beta1@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
            "terms_accepted": True,
        }
        with patch.object(auth, "INVITE_ONLY_REGISTRATION", True), \
             patch.object(auth, "BETA_INVITE_CODES", ("INVITE-ALPHA-2026",)):
            # Missing invite code -> 403
            r_missing = self.client.post("/api/auth/register", json=base_payload)
            self.assertEqual(r_missing.status_code, 403)
            self.assertNotIn("INVITE-ALPHA-2026", r_missing.text)

            # Wrong invite code -> 403
            r_wrong = self.client.post(
                "/api/auth/register",
                json={**base_payload, "invite_code": "WRONG-CODE"},
            )
            self.assertEqual(r_wrong.status_code, 403)

            # Valid invite code -> 201 and always role=user
            r_ok = self.client.post(
                "/api/auth/register",
                json={**base_payload, "invite_code": "INVITE-ALPHA-2026"},
            )
            self.assertEqual(r_ok.status_code, 201)
            self.assertEqual(r_ok.json()["role"], "user")
            self.assertNotIn("INVITE-ALPHA-2026", r_ok.text)

        # Invite-only disabled allows normal signup without invite code
        with patch.object(auth, "INVITE_ONLY_REGISTRATION", False):
            r_open = self.client.post(
                "/api/auth/register",
                json={
                    **base_payload,
                    "email": "open_signup@example.com",
                },
            )
            self.assertEqual(r_open.status_code, 201)

    def test_resend_email_provider_mocked_success_failure_and_prod_guard(self) -> None:
        import json
        import httpx

        captured = {}

        def ok_handler(req: httpx.Request) -> httpx.Response:
            captured["url"] = str(req.url)
            captured["auth"] = req.headers.get("authorization")
            captured["body"] = json.loads(req.content.decode("utf-8"))
            return httpx.Response(200, json={"id": "email_123"})

        with httpx.Client(transport=httpx.MockTransport(ok_handler)) as c:
            prov = ResendEmailVerificationProvider(
                api_key="re_dummy_key",
                from_email="noreply@firstpr.dev",
                verify_url_base="https://app.firstpr.dev/verify-email",
                client=c,
            )
            prov.send_verification(to_email="tester@example.com", verification_token="tok_abc")

        self.assertEqual(captured["url"], "https://api.resend.com/emails")
        self.assertEqual(captured["auth"], "Bearer re_dummy_key")
        self.assertEqual(captured["body"]["to"], ["tester@example.com"])
        self.assertIn("https://app.firstpr.dev/verify-email?token=tok_abc", captured["body"]["text"])

        def fail_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(422, json={"message": "invalid from"})

        with httpx.Client(transport=httpx.MockTransport(fail_handler)) as c:
            prov_fail = ResendEmailVerificationProvider(
                api_key="re_dummy_key",
                from_email="bad@firstpr.dev",
                client=c,
            )
            with self.assertRaises(EmailDeliveryError):
                prov_fail.send_verification(to_email="tester@example.com", verification_token="tok_abc")

        # NoOp must be rejected in staging/production
        with patch.object(owner_router, "APP_ENV", "production"), \
             patch.object(owner_router, "EMAIL_PROVIDER", "noop"), \
             patch.object(owner_router, "_email_provider", None):
            with self.assertRaises(EmailDeliveryError):
                get_email_provider()

    def test_expired_email_verification_token_rejected(self) -> None:
        from datetime import datetime, timedelta, timezone

        reg = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Expire User",
                "email": "expire@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        )
        self.assertEqual(reg.status_code, 201)
        uid = reg.json()["id"]

        raw_tok = "expired_token_value_1234567890"
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with database.get_engine().begin() as conn:
            conn.execute(
                insert(database.email_verification_tokens).values(
                    user_id=uid,
                    token_hash=owner_router._hash_secret_value(raw_tok),
                    expires_at=past,
                    used_at=None,
                    created_at=past,
                )
            )

        res = self.client.post("/api/owner/email/confirm", json={"token": raw_tok})
        self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
