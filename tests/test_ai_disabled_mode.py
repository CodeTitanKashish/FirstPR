"""Tests for safely disabled AI mode (AI_MENTOR_ENABLED=false default)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import ai_router, ai_service, code_suggestion_service, database, suggestion_router
from backend.config import AI_MENTOR_ENABLED, validate_production_config
from backend.main import app


class AIDisabledModeTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.client = TestClient(app)

    def _register_and_login(self, email: str) -> None:
        res = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "AI Disabled Tester",
                "email": email,
                "password": "StrongPassword1",
                "confirm_password": "StrongPassword1",
                "terms_accepted": True,
            },
        )
        self.assertEqual(res.status_code, 201)

    def test_ai_mentor_enabled_defaults_to_false(self) -> None:
        self.assertFalse(AI_MENTOR_ENABLED)

    def test_validate_production_config_allows_missing_gemini_key_when_disabled(self) -> None:
        base_cfg = dict(
            app_env="production",
            database_url="postgresql+psycopg://u:p@db.example.com/firstpr?sslmode=require",
            cookie_secure=True,
            frontend_origins=["https://firstpr.onrender.com"],
            r2_bucket="firstpr-storage",
            r2_endpoint_url="https://s3.dbbyte.com",
            r2_access_key_id="ak",
            r2_secret_access_key="sk",
            email_provider="resend",
            resend_api_key="re_placeholder",
            email_from="no-reply@firstpr.dev",
            email_verify_url_base="https://firstpr.onrender.com/verify-email",
        )
        # Disabled + empty GEMINI_API_KEY must succeed
        validate_production_config(**base_cfg, ai_mentor_enabled=False, gemini_api_key="")
        # Enabled + empty GEMINI_API_KEY must fail fast
        with self.assertRaises(RuntimeError) as ctx:
            validate_production_config(**base_cfg, ai_mentor_enabled=True, gemini_api_key="")
        self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_mentor_status_and_explain_disabled_with_zero_external_calls(self) -> None:
        with patch.object(ai_router, "AI_MENTOR_ENABLED", False), patch.object(
            ai_service, "AI_MENTOR_ENABLED", False
        ):
            status_res = self.client.get("/api/mentor/status")
            self.assertEqual(status_res.status_code, 200)
            self.assertEqual(
                status_res.json(),
                {
                    "configured": False,
                    "provider": None,
                    "model": None,
                    "require_auth": True,
                },
            )

            # Authentication remains mandatory even when disabled
            guest_res = self.client.post(
                "/api/mentor/explain",
                json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 1},
            )
            self.assertEqual(guest_res.status_code, 401)

            self._register_and_login("mentor_off@example.com")
            with patch("httpx.AsyncClient") as mock_http:
                explain_res = self.client.post(
                    "/api/mentor/explain",
                    json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 1},
                )
            self.assertEqual(explain_res.status_code, 503)
            self.assertIn("disabled", explain_res.json()["detail"].lower())
            mock_http.assert_not_called()

    def test_suggestions_status_and_generate_disabled_with_zero_external_calls(self) -> None:
        self._register_and_login("suggest_off@example.com")
        with patch.object(suggestion_router, "AI_MENTOR_ENABLED", False), patch.object(
            code_suggestion_service, "AI_MENTOR_ENABLED", False
        ):
            status_res = self.client.get("/api/suggestions/status")
            self.assertEqual(status_res.status_code, 200)
            self.assertFalse(status_res.json()["configured"])
            self.assertIsNone(status_res.json()["provider"])

            with patch("httpx.AsyncClient") as mock_http:
                gen_res = self.client.post(
                    "/api/suggestions/generate",
                    json={
                        "owner": "tiangolo",
                        "repo": "fastapi",
                        "issue_number": 1,
                        "file_paths": ["README.md"],
                    },
                )
            self.assertEqual(gen_res.status_code, 503)
            self.assertIn("disabled", gen_res.json()["detail"].lower())
            mock_http.assert_not_called()

    def test_enabled_mode_without_api_key_returns_not_configured(self) -> None:
        with patch.object(ai_service, "AI_MENTOR_ENABLED", True), patch.object(
            ai_service, "GEMINI_API_KEY", ""
        ):
            with self.assertRaises(ai_service.AIMentorUnavailableError) as ctx:
                ai_service.get_mentor_provider()
            self.assertIn("not configured", ctx.exception.message.lower())


if __name__ == "__main__":
    unittest.main()
