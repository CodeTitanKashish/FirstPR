"""Focused tests for Phase 10 P0 + P1 integration remediation.

Zero live GitHub, Gemini, R2, or email requests are made.
"""

from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from backend import database
from backend.bootstrap_owner import bootstrap_owner
from backend.config import validate_production_config
from backend.main import app
from backend.owner_router import _totp_at, create_email_verification_token
from backend.storage_service import (
    InMemoryObjectStorage,
    ObjectIntegrityError,
    S3ObjectStorage,
    reset_object_storage,
)


class Phase10RemediationTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        reset_object_storage(InMemoryObjectStorage())
        self.client = TestClient(app)

    def test_validate_production_config_rejects_insecure_settings(self) -> None:
        valid = dict(
            app_env="production",
            database_url="postgresql+psycopg://u:p@db.example.com/firstpr?sslmode=require",
            cookie_secure=True,
            frontend_origins=["https://app.firstpr.dev"],
            r2_bucket="firstpr-prod",
            r2_endpoint_url="https://account.r2.cloudflarestorage.com",
            r2_access_key_id="ak",
            r2_secret_access_key="sk",
            gemini_api_key="gem",
            ai_mentor_enabled=True,
            email_provider="resend",
            resend_api_key="re_test_key_placeholder",
            email_from="no-reply@firstpr.dev",
            email_verify_url_base="https://app.firstpr.dev/verify-email",
        )
        # Valid configuration passes for both production and staging
        validate_production_config(**valid)
        validate_production_config(**{**valid, "app_env": "staging"})

        # Development and test modes are unaffected
        validate_production_config(app_env="development", email_provider="noop", resend_api_key="")
        validate_production_config(app_env="test", email_provider="noop", resend_api_key="")

        # Each insecure/missing field must fail fast in both production and staging
        cases = [
            {**valid, "database_url": ""},
            {**valid, "database_url": "sqlite:///local.db"},
            {**valid, "database_url": "postgresql+psycopg://u:p@db.example.com/firstpr"},
            {**valid, "cookie_secure": False},
            {**valid, "frontend_origins": ["http://localhost:5173"]},
            {**valid, "frontend_origins": ["http://app.firstpr.dev"]},
            {**valid, "r2_bucket": ""},
            {**valid, "r2_endpoint_url": "http://insecure.r2.local"},
            {**valid, "gemini_api_key": ""},
            {**valid, "email_provider": "noop"},
            {**valid, "email_provider": ""},
            {**valid, "resend_api_key": ""},
            {**valid, "email_from": ""},
            {**valid, "email_verify_url_base": ""},
            {**valid, "email_verify_url_base": "http://app.firstpr.dev/verify-email"},
            {**valid, "email_verify_url_base": "https://localhost:5173/verify-email"},
        ]
        for env in ("production", "staging"):
            for cfg in cases:
                with self.subTest(env=env, cfg=cfg):
                    with self.assertRaises(RuntimeError) as ctx:
                        validate_production_config(**{**cfg, "app_env": env})
                    # Ensure secret values never leak in error messages
                    self.assertNotIn("re_test_key_placeholder", str(ctx.exception))
                    self.assertNotIn("sk", str(ctx.exception)) if "email_from" not in str(ctx.exception) else None

    def test_ready_endpoint_healthy_and_503_on_db_failure(self) -> None:
        from unittest.mock import patch

        ok = self.client.get("/ready")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json(), {"status": "ready", "database": "connected"})

        with patch("backend.main.get_engine") as mock_engine:
            mock_engine.return_value.connect.side_effect = RuntimeError("sensitive-db-password")
            fail = self.client.get("/ready")
        self.assertEqual(fail.status_code, 503)
        self.assertEqual(fail.json(), {"status": "not_ready", "database": "unavailable"})
        self.assertNotIn("sensitive-db-password", fail.text)

    def test_s3_object_storage_mocked_round_trip_and_integrity(self) -> None:
        fake_client = MagicMock()
        body_mock = MagicMock()
        payload = b"print('hello')\n"
        body_mock.read.return_value = payload
        fake_client.get_object.return_value = {"Body": body_mock}
        fake_client.head_object.return_value = {
            "ContentLength": len(payload),
            "ContentType": "text/plain",
            "Metadata": {"sha256": "abc"},
        }

        s3 = S3ObjectStorage(
            bucket="firstpr-test",
            endpoint_url="https://r2.example.com",
            access_key_id="ak",
            secret_access_key="sk",
            client=fake_client,
        )
        meta = s3.put("users/1/suggestions/1/proposed.txt", payload, content_type="text/plain")
        fake_client.put_object.assert_called_once()
        self.assertEqual(s3.get("users/1/suggestions/1/proposed.txt", expected_sha256=meta.sha256), payload)

        with self.assertRaises(ObjectIntegrityError):
            s3.get("users/1/suggestions/1/proposed.txt", expected_sha256="0" * 64)

        self.assertTrue(s3.exists("users/1/suggestions/1/proposed.txt"))
        s3.delete("users/1/suggestions/1/proposed.txt")
        fake_client.delete_object.assert_called_once()

    def test_s3_object_storage_uses_path_style_addressing(self) -> None:
        import sys
        import types
        from unittest.mock import patch

        fake_boto3 = types.ModuleType("boto3")
        mock_client_fn = MagicMock(return_value=MagicMock())
        fake_boto3.client = mock_client_fn

        fake_botocore = types.ModuleType("botocore")
        fake_botocore_config = types.ModuleType("botocore.config")

        class _FakeConfig:
            def __init__(self, *, s3: dict[str, str]) -> None:
                self.s3 = s3

        fake_botocore_config.Config = _FakeConfig
        fake_botocore.config = fake_botocore_config

        with patch.dict(
            sys.modules,
            {
                "boto3": fake_boto3,
                "botocore": fake_botocore,
                "botocore.config": fake_botocore_config,
            },
        ):
            S3ObjectStorage(
                bucket="firstpr-storage",
                endpoint_url="https://s3.dbbyte.com",
                access_key_id="ak-placeholder",
                secret_access_key="sk-placeholder",
                region_name="auto",
            )

        mock_client_fn.assert_called_once()
        args, kwargs = mock_client_fn.call_args
        self.assertEqual(args, ("s3",))
        self.assertEqual(kwargs["endpoint_url"], "https://s3.dbbyte.com")
        self.assertEqual(kwargs["aws_access_key_id"], "ak-placeholder")
        self.assertEqual(kwargs["aws_secret_access_key"], "sk-placeholder")
        self.assertEqual(kwargs["region_name"], "auto")
        self.assertEqual(kwargs["config"].s3, {"addressing_style": "path"})

    def test_owner_totp_mfa_recovery_codes_email_verify_and_audit_logs(self) -> None:
        token = "b" * 32
        owner_id = bootstrap_owner(
            email="sole_owner@example.com",
            full_name="Sole Owner",
            password="OwnerStrongPassword123!",
            provided_token=token,
            expected_token=token,
        )

        # Log in as owner
        login = self.client.post(
            "/api/auth/login",
            json={"email": "sole_owner@example.com", "password": "OwnerStrongPassword123!"},
        )
        self.assertEqual(login.status_code, 200)

        # Audit logs blocked before email verification & MFA
        self.assertEqual(self.client.get("/api/owner/audit-logs").status_code, 403)

        # Enroll MFA
        enroll = self.client.post("/api/owner/mfa/enroll")
        self.assertEqual(enroll.status_code, 200)
        secret = enroll.json()["secret"]
        self.assertIn("otpauth://totp/FirstPR:", enroll.json()["otpauth_uri"])

        # Reject invalid TOTP code
        self.assertEqual(self.client.post("/api/owner/mfa/verify", json={"code": "000000"}).status_code, 400)

        # Verify valid TOTP code -> enables MFA and returns 8 single-use recovery codes
        valid_code = _totp_at(secret, int(time.time()) // 30)
        verify = self.client.post("/api/owner/mfa/verify", json={"code": valid_code})
        self.assertEqual(verify.status_code, 200)
        self.assertTrue(verify.json()["mfa_enabled"])
        codes = verify.json()["recovery_codes"]
        self.assertEqual(len(codes), 8)

        # Re-enrollment must be refused once MFA is active (prevents MFA downgrade)
        self.assertEqual(self.client.post("/api/owner/mfa/enroll").status_code, 409)

        # Recovery code is single-use
        self.assertEqual(
            self.client.post("/api/owner/recovery/consume", json={"code": codes[0]}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/owner/recovery/consume", json={"code": codes[0]}).status_code,
            400,
        )

        # Email verification token works once
        with database.get_engine().connect() as conn:
            raw_verify_token = create_email_verification_token(conn, owner_id)
            conn.commit()
        self.assertEqual(
            self.client.post("/api/owner/email/confirm", json={"token": raw_verify_token}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/api/owner/email/confirm", json={"token": raw_verify_token}).status_code,
            400,
        )

        # Now owner can read immutable audit logs
        logs_res = self.client.get("/api/owner/audit-logs")
        self.assertEqual(logs_res.status_code, 200)
        actions = {entry["action"] for entry in logs_res.json()}
        self.assertIn("owner.bootstrap", actions)
        self.assertIn("owner.mfa.enabled", actions)
        self.assertIn("owner.recovery_code.consumed", actions)
        self.assertIn("user.email_verified", actions)

        # Ordinary user cannot access owner MFA or audit endpoints
        user_client = TestClient(app)
        self.assertEqual(
            user_client.post(
                "/api/auth/register",
                json={
                    "full_name": "Regular",
                    "email": "regular_p10@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                },
            ).status_code,
            201,
        )
        self.assertEqual(user_client.post("/api/owner/mfa/enroll").status_code, 403)
        self.assertEqual(user_client.get("/api/owner/audit-logs").status_code, 403)


if __name__ == "__main__":
    unittest.main()
