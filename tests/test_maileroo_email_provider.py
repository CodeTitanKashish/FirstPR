"""Mocked unit tests for MailerooEmailVerificationProvider and config validation.

Zero live emails or network requests are made.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import httpx

from backend import owner_router
from backend.config import validate_production_config
from backend.owner_router import (
    MAILEROO_API_URL,
    EmailDeliveryError,
    MailerooEmailVerificationProvider,
    get_email_provider,
)


class MailerooEmailProviderTests(unittest.TestCase):
    def test_send_verification_uses_maileroo_v2_contract(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "message": "Email sent successfully.",
                    "data": {"reference_id": "507f1f77bcf86cd799439011"},
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        provider = MailerooEmailVerificationProvider(
            api_key="test_maileroo_key_placeholder",
            from_email="no-reply@verified.example.com",
            from_name="FirstPR",
            verify_url_base="https://app.firstpr.dev/verify-email",
            client=client,
        )
        provider.send_verification(
            to_email="owner@example.com",
            verification_token="tok_1234567890abcdef",
        )

        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(str(req.url), MAILEROO_API_URL)
        self.assertEqual(req.method, "POST")
        self.assertEqual(req.headers.get("X-Api-Key"), "test_maileroo_key_placeholder")
        self.assertEqual(req.headers.get("Content-Type"), "application/json")

        payload = json.loads(req.content)
        self.assertEqual(
            payload["from"],
            {"address": "no-reply@verified.example.com", "display_name": "FirstPR"},
        )
        self.assertEqual(payload["to"], [{"address": "owner@example.com"}])
        self.assertEqual(payload["subject"], "Verify your FirstPR email address")
        self.assertIn(
            "https://app.firstpr.dev/verify-email?token=tok_1234567890abcdef",
            payload["plain"],
        )

    def test_send_password_reset_and_display_name_parsing(self) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json={"success": True})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        provider = MailerooEmailVerificationProvider(
            api_key="test_maileroo_key_placeholder",
            from_email="FirstPR Support <support@verified.example.com>",
            client=client,
        )
        provider.send_password_reset(
            to_email="user@example.com",
            reset_url="https://app.firstpr.dev/reset-password?token=abc123",
            expires_minutes=30,
        )

        payload = json.loads(captured[0].content)
        self.assertEqual(
            payload["from"],
            {"address": "support@verified.example.com", "display_name": "FirstPR Support"},
        )
        self.assertIn("reset-password?token=abc123", payload["plain"])
        self.assertIn("30 minutes", payload["plain"])

    def test_error_handling_for_rejection_success_false_timeout_and_missing_creds(self) -> None:
        with self.assertRaises(EmailDeliveryError):
            MailerooEmailVerificationProvider(api_key="", from_email="a@example.com")

        # HTTP 401 rejected
        c_401 = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(401, json={"success": False, "message": "Invalid key"})
            )
        )
        p_401 = MailerooEmailVerificationProvider(
            api_key="bad_key", from_email="a@example.com", client=c_401
        )
        with self.assertRaises(EmailDeliveryError) as ctx_401:
            p_401.send_verification(to_email="b@example.com", verification_token="tok")
        self.assertNotIn("bad_key", str(ctx_401.exception))

        # HTTP 200 with success=false rejected
        c_false = httpx.Client(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"success": False, "message": "Rejected"})
            )
        )
        p_false = MailerooEmailVerificationProvider(
            api_key="k", from_email="a@example.com", client=c_false
        )
        with self.assertRaises(EmailDeliveryError):
            p_false.send_verification(to_email="b@example.com", verification_token="tok")

        # Timeout handled cleanly
        def timeout_handler(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout")

        c_to = httpx.Client(transport=httpx.MockTransport(timeout_handler))
        p_to = MailerooEmailVerificationProvider(
            api_key="k", from_email="a@example.com", client=c_to
        )
        with self.assertRaises(EmailDeliveryError):
            p_to.send_verification(to_email="b@example.com", verification_token="tok")

    def test_get_email_provider_selects_maileroo(self) -> None:
        with patch.object(owner_router, "_email_provider", None), patch.object(
            owner_router, "EMAIL_PROVIDER", "maileroo"
        ), patch.object(owner_router, "MAILEROO_API_KEY", "k_placeholder"), patch.object(
            owner_router, "EMAIL_FROM", "no-reply@verified.example.com"
        ), patch.object(owner_router, "EMAIL_FROM_NAME", "FirstPR"):
            provider = get_email_provider()
        self.assertIsInstance(provider, MailerooEmailVerificationProvider)

    def test_validate_production_config_supports_maileroo_and_requires_key(self) -> None:
        base = dict(
            app_env="production",
            database_url="postgresql+psycopg://u:p@db.example.com/firstpr?sslmode=require",
            cookie_secure=True,
            frontend_origins=["https://firstpr.onrender.com"],
            r2_bucket="firstpr-storage",
            r2_endpoint_url="https://s3.dbbyte.com",
            r2_access_key_id="ak",
            r2_secret_access_key="sk",
            ai_mentor_enabled=False,
            email_from="no-reply@verified.example.com",
            email_verify_url_base="https://firstpr.onrender.com/verify-email",
        )
        # Valid Maileroo config passes without RESEND_API_KEY
        validate_production_config(
            **base,
            email_provider="maileroo",
            resend_api_key="",
            maileroo_api_key="maileroo_key_placeholder",
        )
        # Missing MAILEROO_API_KEY fails fast without leaking anything
        with self.assertRaises(RuntimeError) as ctx:
            validate_production_config(
                **base,
                email_provider="maileroo",
                resend_api_key="",
                maileroo_api_key="",
            )
        self.assertIn("MAILEROO_API_KEY", str(ctx.exception))

    def test_build_verification_url_normalizes_to_frontend_verify_email_route(self) -> None:
        token = "tok_abc123"
        expected = f"https://firstpr-api-ztns.onrender.com/verify-email?token={token}"
        for base in (
            "https://firstpr-api-ztns.onrender.com/verify-email",
            "https://firstpr-api-ztns.onrender.com/verify-email/",
            "https://firstpr-api-ztns.onrender.com",
            "https://firstpr-api-ztns.onrender.com/",
            "https://firstpr-api-ztns.onrender.com/api/owner/email/confirm",
            "https://firstpr-api-ztns.onrender.com/api/verify-email",
        ):
            with self.subTest(base=base):
                self.assertEqual(
                    owner_router._build_verification_url(base, token),
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
