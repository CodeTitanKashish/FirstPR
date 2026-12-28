"""Focused tests for Phase 2 Owner Control Center backend APIs."""

from __future__ import annotations

import time
import unittest

from fastapi.testclient import TestClient

from backend import database
from backend.bootstrap_owner import bootstrap_owner
from backend.main import app
from backend.owner_router import _totp_at


class OwnerControlCenterAPITests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.owner_client = TestClient(app)

    def _setup_verified_mfa_owner(self) -> int:
        token = "p" * 32
        owner_id = bootstrap_owner(
            email="owner_p2@example.com",
            full_name="Owner Two",
            password="OwnerStrongPassword123!",
            provided_token=token,
            expected_token=token,
        )
        self.owner_client.post(
            "/api/auth/login",
            json={"email": "owner_p2@example.com", "password": "OwnerStrongPassword123!"},
        )
        secret = self.owner_client.post("/api/owner/mfa/enroll").json()["secret"]
        code = _totp_at(secret, int(time.time()) // 30)
        self.assertEqual(
            self.owner_client.post("/api/owner/mfa/verify", json={"code": code}).status_code,
            200,
        )
        with database.get_engine().begin() as conn:
            conn.execute(
                database.users.update()
                .where(database.users.c.id == owner_id)
                .values(email_verified=1)
            )
        return owner_id

    def test_all_owner_control_center_endpoints_require_owner(self) -> None:
        user_client = TestClient(app)
        user_client.post(
            "/api/auth/register",
            json={
                "full_name": "Regular User",
                "email": "regular_p2@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        )
        self.assertEqual(user_client.get("/api/owner/overview").status_code, 403)
        self.assertEqual(user_client.get("/api/owner/users").status_code, 403)
        self.assertEqual(user_client.post("/api/owner/users/1/revoke-sessions").status_code, 403)
        self.assertEqual(user_client.get("/api/owner/audit-logs").status_code, 403)

    def test_overview_users_revoke_sessions_and_filtered_audit_logs(self) -> None:
        owner_id = self._setup_verified_mfa_owner()

        u1 = TestClient(app)
        u1_id = u1.post(
            "/api/auth/register",
            json={
                "full_name": "Alice Dev",
                "email": "alice_p2@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "terms_accepted": True,
            },
        ).json()["id"]

        # Overview reflects real DB counts
        ov = self.owner_client.get("/api/owner/overview")
        self.assertEqual(ov.status_code, 200)
        self.assertEqual(ov.json()["total_users"], 2)
        self.assertEqual(ov.json()["verified_users"], 1)
        self.assertEqual(ov.json()["active_sessions"], 2)
        self.assertFalse(ov.json()["ai_mentor_enabled"])

        # Users list paginates, filters, and never exposes sensitive fields
        users_res = self.owner_client.get("/api/owner/users?limit=1&offset=0&role=user&search=alice")
        self.assertEqual(users_res.status_code, 200)
        payload = users_res.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(len(payload["items"]), 1)
        item = payload["items"][0]
        self.assertEqual(item["email"], "alice_p2@example.com")
        self.assertEqual(item["active_sessions"], 1)
        self.assertNotIn("password_hash", item)
        self.assertNotIn("mfa_secret", item)

        # Invalid role filter rejected
        self.assertEqual(self.owner_client.get("/api/owner/users?role=superadmin").status_code, 422)

        # Revoke sessions invalidates target user's session immediately
        rev = self.owner_client.post(f"/api/owner/users/{u1_id}/revoke-sessions")
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json(), {"user_id": u1_id, "revoked_sessions": 1})
        self.assertEqual(u1.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.owner_client.post("/api/owner/users/9999/revoke-sessions").status_code, 404)

        # Audit logs support pagination and action/actor filtering
        logs = self.owner_client.get(
            f"/api/owner/audit-logs?limit=10&offset=0&action=owner.user.sessions_revoked&actor_user_id={owner_id}"
        )
        self.assertEqual(logs.status_code, 200)
        self.assertEqual(len(logs.json()), 1)
        self.assertEqual(logs.json()[0]["action"], "owner.user.sessions_revoked")


if __name__ == "__main__":
    unittest.main()
