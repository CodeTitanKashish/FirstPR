"""Focused tests for owner-only beta invitation code management."""

from __future__ import annotations

import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, database
from backend.bootstrap_owner import bootstrap_owner
from backend.main import app
from backend.owner_router import _totp_at


class OwnerInvitationManagementTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        self.owner_client = TestClient(app)

    def _bootstrap_owner_session(self, *, verify_email: bool = True, enable_mfa: bool = True) -> int:
        token = "i" * 32
        owner_id = bootstrap_owner(
            email="owner_inv@example.com",
            full_name="Owner Invite",
            password="OwnerStrongPassword123!",
            provided_token=token,
            expected_token=token,
        )
        self.assertEqual(
            self.owner_client.post(
                "/api/auth/login",
                json={"email": "owner_inv@example.com", "password": "OwnerStrongPassword123!"},
            ).status_code,
            200,
        )
        if enable_mfa:
            secret = self.owner_client.post("/api/owner/mfa/enroll").json()["secret"]
            code = _totp_at(secret, int(time.time()) // 30)
            self.assertEqual(
                self.owner_client.post("/api/owner/mfa/verify", json={"code": code}).status_code,
                200,
            )
        if verify_email:
            with database.get_engine().begin() as conn:
                conn.execute(
                    database.users.update()
                    .where(database.users.c.id == owner_id)
                    .values(email_verified=1)
                )
        return owner_id

    def test_invitation_endpoints_require_owner_with_verified_email_and_mfa(self) -> None:
        anon = TestClient(app)
        self.assertEqual(anon.get("/api/owner/invitations").status_code, 401)
        self.assertEqual(anon.post("/api/owner/invitations", json={"max_uses": 1}).status_code, 401)
        self.assertEqual(anon.post("/api/owner/invitations/1/revoke").status_code, 401)

        user_client = TestClient(app)
        self.assertEqual(
            user_client.post(
                "/api/auth/register",
                json={
                    "full_name": "Regular User",
                    "email": "regular_inv@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                },
            ).status_code,
            201,
        )
        self.assertEqual(user_client.get("/api/owner/invitations").status_code, 403)
        self.assertEqual(user_client.post("/api/owner/invitations", json={"max_uses": 1}).status_code, 403)
        self.assertEqual(user_client.post("/api/owner/invitations/1/revoke").status_code, 403)

        self._bootstrap_owner_session(verify_email=False, enable_mfa=False)
        self.assertEqual(self.owner_client.get("/api/owner/invitations").status_code, 403)
        self.assertEqual(
            self.owner_client.post("/api/owner/invitations", json={"max_uses": 1}).status_code,
            403,
        )

    def test_create_list_use_exhaust_expire_and_revoke_invitations(self) -> None:
        self._bootstrap_owner_session()

        # Past expiry and invalid max_uses are rejected.
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.assertEqual(
            self.owner_client.post(
                "/api/owner/invitations",
                json={"max_uses": 1, "expires_at": past},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.owner_client.post("/api/owner/invitations", json={"max_uses": 0}).status_code,
            422,
        )

        # Create a 2-use invitation with future expiry.
        future = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        created = self.owner_client.post(
            "/api/owner/invitations",
            json={"max_uses": 2, "expires_at": future},
        )
        self.assertEqual(created.status_code, 201)
        inv = created.json()
        self.assertTrue(inv["code"].startswith("FPR-"))
        self.assertEqual(inv["max_uses"], 2)
        self.assertEqual(inv["uses_count"], 0)
        self.assertEqual(inv["status"], "active")
        self.assertEqual(created.headers["cache-control"], "no-store")

        # Only the hash is stored.
        with database.get_engine().connect() as conn:
            stored = conn.execute(database.invitation_codes.select()).mappings().one()
        self.assertEqual(stored["code_hash"], auth.hash_invitation_code(inv["code"]))
        self.assertNotIn(inv["code"], [str(value) for value in stored.values()])

        # Register 2 users with the code, 3rd must fail (exhausted).
        with patch.object(auth, "INVITE_ONLY_REGISTRATION", True), \
             patch.object(auth, "BETA_INVITE_CODES", ("LEGACY-CODE-1",)):
            r1 = TestClient(app).post(
                "/api/auth/register",
                json={
                    "full_name": "Beta One",
                    "email": "b1@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                    "invite_code": inv["code"],
                },
            )
            self.assertEqual(r1.status_code, 201)
            self.assertEqual(r1.json()["role"], "user")

            # An unknown code, or the stored hash itself, must not work.
            for bad in ("FPR-AAAA-AAAA-AAAA", auth.hash_invitation_code(inv["code"])):
                rejected = TestClient(app).post(
                    "/api/auth/register",
                    json={
                        "full_name": "Bad Code",
                        "email": "bad@example.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                        "terms_accepted": True,
                        "invite_code": bad,
                    },
                )
                self.assertEqual(rejected.status_code, 403)

            # Duplicate email must not consume the remaining use.
            r_dup = TestClient(app).post(
                "/api/auth/register",
                json={
                    "full_name": "Beta Dup",
                    "email": "b1@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                    "invite_code": inv["code"],
                },
            )
            self.assertEqual(r_dup.status_code, 409)

            r2 = TestClient(app).post(
                "/api/auth/register",
                json={
                    "full_name": "Beta Two",
                    "email": "b2@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                    "invite_code": inv["code"],
                },
            )
            self.assertEqual(r2.status_code, 201)

            r3 = TestClient(app).post(
                "/api/auth/register",
                json={
                    "full_name": "Beta Three",
                    "email": "b3@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                    "invite_code": inv["code"],
                },
            )
            self.assertEqual(r3.status_code, 403)

            # Create another code, revoke it, verify it is blocked.
            inv2 = self.owner_client.post("/api/owner/invitations", json={"max_uses": 5}).json()
            rev = self.owner_client.post(f"/api/owner/invitations/{inv2['id']}/revoke")
            self.assertEqual(rev.status_code, 200)
            self.assertEqual(rev.json()["status"], "revoked")
            self.assertNotIn("code", rev.json())
            # Revoke is idempotent.
            self.assertEqual(
                self.owner_client.post(f"/api/owner/invitations/{inv2['id']}/revoke").status_code,
                200,
            )
            self.assertEqual(
                TestClient(app).post(
                    "/api/auth/register",
                    json={
                        "full_name": "Beta Revoked",
                        "email": "brev@example.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                        "terms_accepted": True,
                        "invite_code": inv2["code"],
                    },
                ).status_code,
                403,
            )

            # Create a code and expire it in DB to verify expired status and rejection.
            inv3 = self.owner_client.post("/api/owner/invitations", json={"max_uses": 5}).json()
            with database.get_engine().begin() as conn:
                conn.execute(
                    database.invitation_codes.update()
                    .where(database.invitation_codes.c.id == inv3["id"])
                    .values(expires_at=past)
                )
            self.assertEqual(
                TestClient(app).post(
                    "/api/auth/register",
                    json={
                        "full_name": "Beta Expired",
                        "email": "bexp@example.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                        "terms_accepted": True,
                        "invite_code": inv3["code"],
                    },
                ).status_code,
                403,
            )

            # Legacy env invite code still works.
            self.assertEqual(
                TestClient(app).post(
                    "/api/auth/register",
                    json={
                        "full_name": "Legacy User",
                        "email": "legacy@example.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                        "terms_accepted": True,
                        "invite_code": "LEGACY-CODE-1",
                    },
                ).status_code,
                201,
            )

        listed = self.owner_client.get("/api/owner/invitations")
        self.assertEqual(listed.status_code, 200)
        by_id = {row["id"]: row for row in listed.json()}
        for row in listed.json():
            self.assertNotIn("code", row)
            self.assertNotIn("code_hash", row)
        self.assertEqual(by_id[inv["id"]]["status"], "exhausted")
        self.assertEqual(by_id[inv["id"]]["uses_count"], 2)
        self.assertEqual(by_id[inv2["id"]]["status"], "revoked")
        self.assertEqual(by_id[inv3["id"]]["status"], "expired")

        # Audit logs record create/revoke actions without leaking codes.
        logs = self.owner_client.get("/api/owner/audit-logs").json()
        actions = {entry["action"] for entry in logs}
        self.assertIn("owner.invitation.created", actions)
        self.assertIn("owner.invitation.revoked", actions)
        for entry in logs:
            meta = entry.get("metadata_json") or ""
            self.assertNotIn(inv["code"], meta)
            self.assertNotIn(inv2["code"], meta)
