"""Tests for Phase 10.5 ephemeral workspaces & Phase 10.6 shared DB rate limiting."""

from __future__ import annotations

import unittest

from sqlalchemy import insert

from backend import database
from backend.ai_service import AIMentorRateLimitError
from backend.contribution_service import ephemeral_workspace, resolve_workspace_dir
from backend.rate_limit_service import SharedDBRateLimiter


class Phase105And106Tests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        with database.get_engine().begin() as conn:
            res = conn.execute(
                insert(database.users).values(
                    full_name="RL User",
                    email="rl_shared@example.com",
                    password_hash="h",
                    terms_accepted=1,
                    role="user",
                    created_at="2026-12-26T00:00:00Z",
                )
            )
            self.uid = int(res.inserted_primary_key[0])

    def test_ephemeral_workspace_always_cleaned_up(self) -> None:
        ws_key_holder = ""
        with self.assertRaises(RuntimeError):
            with ephemeral_workspace([{"file_path": "ok.py", "proposed_content": "x=1\n"}]) as (ws_key, ws_path):
                ws_key_holder = ws_key
                self.assertTrue((ws_path / "ok.py").exists())
                raise RuntimeError("simulated mid-operation crash")
        self.assertFalse(resolve_workspace_dir(ws_key_holder).exists())

    def test_shared_rate_limiter_enforces_across_two_instances(self) -> None:
        instance_a = SharedDBRateLimiter(scope="suggestions", per_minute=2, per_hour=3)
        instance_b = SharedDBRateLimiter(scope="suggestions", per_minute=2, per_hour=3)

        t0 = 1_800_000_000
        instance_a.check_and_record(self.uid, now_epoch=t0)
        instance_b.check_and_record(self.uid, now_epoch=t0 + 10)

        # Third request in same minute rejected even though routed to instance_a
        with self.assertRaises(AIMentorRateLimitError):
            instance_a.check_and_record(self.uid, now_epoch=t0 + 20)

        # After 61s, minute window resets, 3rd hourly request allowed
        instance_b.check_and_record(self.uid, now_epoch=t0 + 61)

        # 4th hourly request rejected across both instances
        with self.assertRaises(AIMentorRateLimitError):
            instance_a.check_and_record(self.uid, now_epoch=t0 + 120)


if __name__ == "__main__":
    unittest.main()
