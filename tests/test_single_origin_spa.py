"""Tests for single-origin SPA serving, static assets, API 404s, traversal defense, and cookies."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from fastapi.staticfiles import StaticFiles

from backend import database, main as main_module
from backend.config import validate_production_config


class SingleOriginSPATests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.dist_dir = Path(self.tmpdir.name).resolve()
        (self.dist_dir / "assets").mkdir(parents=True, exist_ok=True)
        (self.dist_dir / "index.html").write_text(
            "<!doctype html><html><body>FirstPR SPA</body></html>",
            encoding="utf-8",
        )
        (self.dist_dir / "assets" / "app.js").write_text(
            "console.log('firstpr');",
            encoding="utf-8",
        )
        self.old_dist_dir = main_module.FRONTEND_DIST_DIR
        main_module.FRONTEND_DIST_DIR = self.dist_dir
        self.client = TestClient(main_module.app)

    def tearDown(self) -> None:
        main_module.FRONTEND_DIST_DIR = self.old_dist_dir
        self.tmpdir.cleanup()

    def test_api_info_returns_json_project_metadata(self) -> None:
        res = self.client.get("/api/info")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json(),
            {
                "project": "FirstPR",
                "team": "APEX_HAYES",
                "message": "Welcome to FirstPR!",
            },
        )

    def test_root_and_spa_routes_serve_index_html(self) -> None:
        for path in ("/", "/login", "/forgot-password", "/reset-password", "/verify-email", "/dashboard"):
            with self.subTest(path=path):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200)
                self.assertIn("text/html", res.headers.get("content-type", ""))
                self.assertIn("FirstPR SPA", res.text)

    def test_static_asset_served_from_dist(self) -> None:
        real_assets_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
        self.assertTrue(real_assets_dir.is_dir(), "Run frontend build first.")
        js_files = list(real_assets_dir.glob("*.js"))
        self.assertTrue(js_files, "Expected at least one built JS asset in frontend/dist/assets.")
        res = self.client.get(f"/assets/{js_files[0].name}")
        self.assertEqual(res.status_code, 200)
        self.assertIn("javascript", res.headers.get("content-type", "").lower())

    def test_unknown_api_routes_return_json_404_not_html(self) -> None:
        for path in ("/api", "/api/does-not-exist", "/api/v1/unknown"):
            with self.subTest(path=path):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 404)
                self.assertIn("application/json", res.headers.get("content-type", ""))
                self.assertEqual(res.json(), {"detail": "API endpoint not found."})

    def test_path_traversal_never_exposes_backend_or_env_files(self) -> None:
        for path in ("/../.env", "/../../backend/config.py", "/..%2f..%2f.env"):
            with self.subTest(path=path):
                res = self.client.get(path)
                self.assertNotIn("SECRET_KEY", res.text)
                self.assertNotIn("GEMINI_API_KEY", res.text)
                self.assertNotIn("def validate_production_config", res.text)

    def test_health_and_ready_preserved(self) -> None:
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/ready").status_code, 200)

    def test_auth_cookie_attributes_use_httponly_and_samesite_lax(self) -> None:
        res = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Cookie Tester",
                "email": "cookie_spa@example.com",
                "password": "StrongPassword1",
                "confirm_password": "StrongPassword1",
                "terms_accepted": True,
            },
        )
        self.assertEqual(res.status_code, 201)
        set_cookie = res.headers.get("set-cookie", "").lower()
        self.assertIn("httponly", set_cookie)
        self.assertIn("samesite=lax", set_cookie)
        self.assertIn("path=/", set_cookie)

    def test_production_config_requires_secure_cookies(self) -> None:
        with self.assertRaises(RuntimeError):
            validate_production_config(
                app_env="production",
                database_url="postgresql+psycopg://u:p@db.example.com/firstpr?sslmode=require",
                cookie_secure=False,
                frontend_origins=["https://firstpr.onrender.com"],
                r2_bucket="firstpr-storage",
                r2_endpoint_url="https://s3.dbbyte.com",
                r2_access_key_id="ak",
                r2_secret_access_key="sk",
                gemini_api_key="gem",
                email_provider="resend",
                resend_api_key="re_placeholder",
                email_from="no-reply@firstpr.dev",
                email_verify_url_base="https://firstpr.onrender.com/verify-email",
            )


if __name__ == "__main__":
    unittest.main()
