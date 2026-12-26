"""Comprehensive mocked tests for Phase 8 Contribution Preparation & Validation.

Uses an isolated temporary SQLite database and mocked GitHub responses.
Zero live GitHub or Gemini API calls are made.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from sqlalchemy import insert, select, update

from backend import database
from backend.config import BASE_DIR
from backend.contribution_service import (
    ContributionWorkspaceError,
    _resolve_safe_file_target,
    cleanup_workspace,
    generate_workspace_key,
    materialize_workspace,
    resolve_workspace_dir,
    validate_prepared_workspace,
)
from backend.github_service import GitHubNetworkError, GitHubRateLimitError
from backend.main import app
from backend.repo_content_service import (
    MAX_FILE_SIZE_BYTES,
    RepoContextBundle,
    RepoFileContent,
    RepoTreeEntry,
    RepoTreeResult,
)
from backend.suggestion_schemas import compute_approval_sha256, compute_unified_diff

SHA_A = "a" * 40
BLOB_1 = "1" * 40
BLOB_2 = "2" * 40


def _make_remote_file(path: str, content: str, blob_sha: str = BLOB_1) -> RepoFileContent:
    return RepoFileContent(
        owner="org",
        repo="demo",
        repository="org/demo",
        commit_sha=SHA_A,
        path=path,
        name=path.rsplit("/", 1)[-1],
        blob_sha=blob_sha,
        size_bytes=len(content.encode("utf-8")),
        html_url=f"https://github.com/org/demo/blob/{SHA_A}/{path}",
        encoding="utf-8",
        line_count=len(content.splitlines()),
        content=content,
        cached=False,
    )


class Phase8WorkspaceAndValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._keys: list[str] = []

    def tearDown(self) -> None:
        for key in self._keys:
            cleanup_workspace(key)

    def _new_key(self) -> str:
        k = generate_workspace_key()
        self._keys.append(k)
        return k

    def test_workspace_isolated_outside_project_root(self) -> None:
        key = self._new_key()
        ws = resolve_workspace_dir(key)
        self.assertNotIn(BASE_DIR.resolve(), ws.parents)
        self.assertNotEqual(ws, BASE_DIR.resolve())

    def test_materialize_rejects_traversal_sensitive_binary_duplicate_and_oversized(self) -> None:
        cases = [
            [{"file_path": "../escape.py", "proposed_content": "x = 1\n"}],
            [{"file_path": ".env", "proposed_content": "KEY=1\n"}],
            [{"file_path": "image.png", "proposed_content": "not really png"}],
            [
                {"file_path": "src/a.py", "proposed_content": "x = 1\n"},
                {"file_path": "src/a.py", "proposed_content": "x = 2\n"},
            ],
            [{"file_path": "src/big.py", "proposed_content": "a" * (MAX_FILE_SIZE_BYTES + 1)}],
        ]
        for files in cases:
            key = self._new_key()
            with self.assertRaises(ContributionWorkspaceError):
                materialize_workspace(key, files)
            # Failed materialization must leave no partial workspace directory behind
            self.assertFalse(resolve_workspace_dir(key).exists())

    def test_validate_python_json_unsupported_and_unexpected_file(self) -> None:
        key = self._new_key()
        files = [
            {"file_path": "src/ok.py", "proposed_content": "def f():\n    return 1\n"},
            {"file_path": "config.json", "proposed_content": json.dumps({"ok": True})},
            {"file_path": "README.md", "proposed_content": "# Hello\n"},
        ]
        ws = materialize_workspace(key, files)
        checks, warnings = validate_prepared_workspace(key, files, run_project_tests=False)

        by_name_path = {(c.check_name, c.file_path): c.status for c in checks}
        self.assertEqual(by_name_path[("file_integrity", "src/ok.py")], "passed")
        self.assertEqual(by_name_path[("syntax_check", "src/ok.py")], "passed")
        self.assertEqual(by_name_path[("syntax_check", "config.json")], "passed")
        self.assertEqual(by_name_path[("syntax_check", "README.md")], "unsupported")
        self.assertEqual(by_name_path[("no_unexpected_files", None)], "passed")
        self.assertEqual(by_name_path[("project_test_suite", None)], "not_run")
        self.assertTrue(len(warnings) >= 1)

        # Requesting project tests returns truthful 'unsupported' (never fakes 'passed')
        checks_t, _ = validate_prepared_workspace(key, files, run_project_tests=True)
        pt = [c for c in checks_t if c.check_name == "project_test_suite"][0]
        self.assertEqual(pt.status, "unsupported")

        # Unexpected unapproved file fails integrity check
        (ws / "unapproved.py").write_text("print(1)\n", encoding="utf-8")
        checks_u, _ = validate_prepared_workspace(key, files, run_project_tests=False)
        unexp = [c for c in checks_u if c.check_name == "no_unexpected_files"][0]
        self.assertEqual(unexp.status, "failed")

    def test_validate_detects_python_and_json_syntax_errors(self) -> None:
        key = self._new_key()
        files = [
            {"file_path": "bad.py", "proposed_content": "def broken(:\n"},
            {"file_path": "bad.json", "proposed_content": "{invalid"},
        ]
        materialize_workspace(key, files)
        checks, _ = validate_prepared_workspace(key, files)
        syntax = {c.file_path: c.status for c in checks if c.check_name == "syntax_check"}
        self.assertEqual(syntax["bad.py"], "failed")
        self.assertEqual(syntax["bad.json"], "failed")

    def test_dangling_symlink_rejected_even_when_target_missing(self) -> None:
        key = self._new_key()
        ws = resolve_workspace_dir(key)
        ws.mkdir(mode=0o700, parents=True, exist_ok=False)

        with patch("pathlib.Path.is_symlink", return_value=True):
            with self.assertRaises(ContributionWorkspaceError) as ctx:
                _resolve_safe_file_target(ws, "src/link.py")
        self.assertIn("Symlink", ctx.exception.message)

    def test_workspace_created_with_0700_mode(self) -> None:
        key = self._new_key()
        recorded_modes: list[int | None] = []
        orig_mkdir = Path.mkdir

        def spy_mkdir(self_path, mode=0o777, parents=False, exist_ok=False):
            recorded_modes.append(mode)
            return orig_mkdir(self_path, mode=mode, parents=parents, exist_ok=exist_ok)

        with patch.object(Path, "mkdir", spy_mkdir):
            materialize_workspace(key, [{"file_path": "ok.py", "proposed_content": "x = 1\n"}])

        self.assertIn(0o700, recorded_modes)


class Phase8RouterIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()

        self.guest = TestClient(app)
        self.user_a = TestClient(app)
        self.user_b = TestClient(app)

        for client, email in (
            (self.user_a, "p8_a@example.com"),
            (self.user_b, "p8_b@example.com"),
        ):
            r = client.post(
                "/api/auth/register",
                json={
                    "full_name": email.split("@")[0],
                    "email": email,
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                },
            )
            self.assertEqual(r.status_code, 201)

        self.user_a_id = self.user_a.get("/api/auth/me").json()["id"]
        self._seed_session_and_suggestions()

    def tearDown(self) -> None:
        # Clean up any created isolated workspaces
        with database.get_engine().connect() as conn:
            rows = conn.execute(select(database.contribution_preparations.c.workspace_key)).all()
            for (ws_key,) in rows:
                cleanup_workspace(ws_key)

    def _seed_session_and_suggestions(self) -> None:
        with database.get_engine().connect() as conn:
            cur = conn.execute(
                insert(database.suggestion_sessions).values(
                    user_id=self.user_a_id,
                    owner="org",
                    repo="demo",
                    issue_number=10,
                    issue_title="Fix greet",
                    issue_updated_at="2026-12-25T00:00:00Z",
                    base_ref="main",
                    base_commit_sha=SHA_A,
                    overall_summary="Summary",
                    limitations="Limits",
                    provider="gemini",
                    model="mock",
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            self.session_id = int(cur.inserted_primary_key[0])

            orig = "def greet():\n    return 'hi'\n"
            prop = "def greet():\n    return 'hello'\n"
            diff = compute_unified_diff("src/app.py", orig, prop, "modify")
            h = compute_approval_sha256(
                base_commit_sha=SHA_A,
                file_path="src/app.py",
                original_blob_sha=BLOB_1,
                proposed_content=prop,
            )
            c1 = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=self.session_id,
                    user_id=self.user_a_id,
                    file_path="src/app.py",
                    change_type="modify",
                    original_blob_sha=BLOB_1,
                    original_content=orig,
                    proposed_content=prop,
                    unified_diff=diff,
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="approved",
                    decided_at="2026-12-25T01:00:00Z",
                    approved_content_sha256=h,
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            self.approved_id = int(c1.inserted_primary_key[0])

            c2 = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=self.session_id,
                    user_id=self.user_a_id,
                    file_path="src/pending.py",
                    change_type="modify",
                    original_blob_sha=BLOB_2,
                    original_content="x=1\n",
                    proposed_content="x=2\n",
                    unified_diff="",
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="pending",
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            self.pending_id = int(c2.inserted_primary_key[0])

            c3 = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=self.session_id,
                    user_id=self.user_a_id,
                    file_path="src/rejected.py",
                    change_type="modify",
                    original_blob_sha=BLOB_2,
                    original_content="y=1\n",
                    proposed_content="y=2\n",
                    unified_diff="",
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="rejected",
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            self.rejected_id = int(c3.inserted_primary_key[0])
            conn.commit()

    def test_guest_restricted_on_all_contribution_endpoints(self) -> None:
        self.assertEqual(self.guest.get("/api/contributions/approved").status_code, 401)
        self.assertEqual(
            self.guest.post("/api/contributions/prepare", json={"session_id": 1, "suggestion_ids": [1]}).status_code,
            401,
        )
        self.assertEqual(self.guest.get("/api/contributions/sessions").status_code, 401)
        self.assertEqual(self.guest.get("/api/contributions/1").status_code, 401)
        self.assertEqual(self.guest.get("/api/contributions/1/diff").status_code, 401)
        self.assertEqual(
            self.guest.post("/api/contributions/1/validate", json={"run_project_tests": False}).status_code,
            401,
        )
        self.assertEqual(self.guest.delete("/api/contributions/1").status_code, 401)

    def test_approved_listing_excludes_pending_and_rejected_and_isolates_users(self) -> None:
        a_list = self.user_a.get("/api/contributions/approved").json()
        self.assertEqual([item["id"] for item in a_list], [self.approved_id])
        self.assertEqual(self.user_b.get("/api/contributions/approved").json(), [])

    def test_prepare_rejects_pending_rejected_tampered_and_stale_snapshot(self) -> None:
        # Attempting to bypass remote snapshot verification must be rejected (422 extra_forbidden)
        r_bypass = self.user_a.post(
            "/api/contributions/prepare",
            json={"session_id": self.session_id, "suggestion_ids": [self.approved_id], "verify_snapshot_remote": False},
        )
        self.assertEqual(r_bypass.status_code, 422)

        # Pending rejected (409)
        r_pend = self.user_a.post(
            "/api/contributions/prepare",
            json={"session_id": self.session_id, "suggestion_ids": [self.pending_id]},
        )
        self.assertEqual(r_pend.status_code, 409)
        self.assertIn("message", r_pend.json()["detail"])

        # Rejected suggestion rejected (409)
        r_rej = self.user_a.post(
            "/api/contributions/prepare",
            json={"session_id": self.session_id, "suggestion_ids": [self.rejected_id]},
        )
        self.assertEqual(r_rej.status_code, 409)

        # Cross-user prepare rejected (404)
        r_cross = self.user_b.post(
            "/api/contributions/prepare",
            json={"session_id": self.session_id, "suggestion_ids": [self.approved_id]},
        )
        self.assertEqual(r_cross.status_code, 404)

        # Stale blob SHA detected via remote verification (409) and no preparation created
        stale_bundle = RepoContextBundle(
            owner="org",
            repo="demo",
            repository="org/demo",
            commit_sha=SHA_A,
            files=[_make_remote_file("src/app.py", "def greet():\n    return 'changed'\n", BLOB_2)],
            total_bytes=30,
        )
        with patch("backend.contribution_router.fetch_files_for_context", new=AsyncMock(return_value=stale_bundle)):
            r_stale = self.user_a.post(
                "/api/contributions/prepare",
                json={"session_id": self.session_id, "suggestion_ids": [self.approved_id]},
            )
        self.assertEqual(r_stale.status_code, 409)
        self.assertIn("blob SHA", r_stale.json()["detail"]["message"])
        self.assertEqual(len(self.user_a.get("/api/contributions/sessions").json()), 0)

        # GitHub rate-limit stops preparation with zero workspace created
        with patch(
            "backend.contribution_router.fetch_files_for_context",
            new=AsyncMock(side_effect=GitHubRateLimitError("Rate limited", limit=60, remaining=0, reset_at=1798251300)),
        ):
            r_rl = self.user_a.post(
                "/api/contributions/prepare",
                json={"session_id": self.session_id, "suggestion_ids": [self.approved_id]},
            )
        self.assertEqual(r_rl.status_code, 429)
        self.assertEqual(len(self.user_a.get("/api/contributions/sessions").json()), 0)

        # GitHub network failure stops preparation safely
        with patch(
            "backend.contribution_router.fetch_files_for_context",
            new=AsyncMock(side_effect=GitHubNetworkError("Network down", status_code=502)),
        ):
            r_net = self.user_a.post(
                "/api/contributions/prepare",
                json={"session_id": self.session_id, "suggestion_ids": [self.approved_id]},
            )
        self.assertEqual(r_net.status_code, 502)
        self.assertEqual(len(self.user_a.get("/api/contributions/sessions").json()), 0)

        # Tampered stored hash rejected (409)
        with database.get_engine().connect() as conn:
            orig_hash = conn.execute(
                select(database.code_suggestions.c.approved_content_sha256).where(
                    database.code_suggestions.c.id == self.approved_id
                )
            ).scalar_one()
            conn.execute(
                update(database.code_suggestions)
                .where(database.code_suggestions.c.id == self.approved_id)
                .values(approved_content_sha256="f" * 64)
            )
            conn.commit()
        r_tamp = self.user_a.post(
            "/api/contributions/prepare",
            json={"session_id": self.session_id, "suggestion_ids": [self.approved_id]},
        )
        self.assertEqual(r_tamp.status_code, 409)
        self.assertIn("SHA-256 mismatch", r_tamp.json()["detail"]["message"])
        # Restore valid hash
        with database.get_engine().connect() as conn:
            conn.execute(
                update(database.code_suggestions)
                .where(database.code_suggestions.c.id == self.approved_id)
                .values(approved_content_sha256=orig_hash)
            )
            conn.commit()

    def test_create_collision_and_truncated_tree_rejected(self) -> None:
        prop = "x = 1\n"
        diff = compute_unified_diff("src/new.py", None, prop, "create")
        h = compute_approval_sha256(
            base_commit_sha=SHA_A,
            file_path="src/new.py",
            original_blob_sha=None,
            proposed_content=prop,
        )
        with database.get_engine().connect() as conn:
            cur = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=self.session_id,
                    user_id=self.user_a_id,
                    file_path="src/new.py",
                    change_type="create",
                    original_blob_sha=None,
                    original_content=None,
                    proposed_content=prop,
                    unified_diff=diff,
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="approved",
                    decided_at="2026-12-25T01:00:00Z",
                    approved_content_sha256=h,
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            create_id = int(cur.inserted_primary_key[0])
            conn.commit()

        truncated_tree = RepoTreeResult(
            owner="org",
            repo="demo",
            repository="org/demo",
            commit_sha=SHA_A,
            truncated=True,
            entries=[],
            total_entries=0,
        )
        with patch("backend.contribution_router.fetch_repository_tree", new=AsyncMock(return_value=truncated_tree)):
            r_trunc = self.user_a.post(
                "/api/contributions/prepare",
                json={"session_id": self.session_id, "suggestion_ids": [create_id]},
            )
        self.assertEqual(r_trunc.status_code, 409)
        self.assertIn("truncated", r_trunc.json()["detail"]["message"])

        collision_tree = RepoTreeResult(
            owner="org",
            repo="demo",
            repository="org/demo",
            commit_sha=SHA_A,
            truncated=False,
            entries=[
                RepoTreeEntry(path="src/new.py", name="new.py", entry_type="file", size_bytes=6, blob_sha=BLOB_1, selectable=True)
            ],
            total_entries=1,
        )
        with patch("backend.contribution_router.fetch_repository_tree", new=AsyncMock(return_value=collision_tree)):
            r_coll = self.user_a.post(
                "/api/contributions/prepare",
                json={"session_id": self.session_id, "suggestion_ids": [create_id]},
            )
        self.assertEqual(r_coll.status_code, 409)
        self.assertIn("already exists", r_coll.json()["detail"]["message"])
        self.assertEqual(len(self.user_a.get("/api/contributions/sessions").json()), 0)

    def test_full_prepare_diff_validate_isolation_and_delete(self) -> None:
        fresh_bundle = RepoContextBundle(
            owner="org",
            repo="demo",
            repository="org/demo",
            commit_sha=SHA_A,
            files=[_make_remote_file("src/app.py", "def greet():\n    return 'hi'\n", BLOB_1)],
            total_bytes=28,
        )
        with patch("backend.contribution_router.fetch_files_for_context", new=AsyncMock(return_value=fresh_bundle)):
            res = self.user_a.post(
                "/api/contributions/prepare",
                json={
                    "session_id": self.session_id,
                    "suggestion_ids": [self.approved_id],
                },
            )
        self.assertEqual(res.status_code, 201)
        prep = res.json()
        prep_id = prep["id"]
        ws_key = prep["workspace_key"]
        self.assertEqual(prep["overall_status"], "prepared")
        self.assertTrue(prep["integrity"]["approval_verified"])
        self.assertTrue(prep["integrity"]["snapshot_verified"])
        self.assertTrue(prep["integrity"]["workspace_isolated"])
        self.assertTrue(prep["integrity"]["original_repo_preserved"])
        self.assertEqual(prep["total_lines_added"], 1)
        self.assertEqual(prep["total_lines_removed"], 1)
        # Never leak internal OS filesystem path
        self.assertNotIn("firstpr_contributions", json.dumps(prep))

        # Cross-user isolation on read, diff, validate, delete
        self.assertEqual(self.user_b.get(f"/api/contributions/{prep_id}").status_code, 404)
        self.assertEqual(self.user_b.get(f"/api/contributions/{prep_id}/diff").status_code, 404)
        self.assertEqual(
            self.user_b.post(f"/api/contributions/{prep_id}/validate", json={"run_project_tests": False}).status_code,
            404,
        )
        self.assertEqual(self.user_b.delete(f"/api/contributions/{prep_id}").status_code, 404)

        # Diff endpoint
        diff_res = self.user_a.get(f"/api/contributions/{prep_id}/diff")
        self.assertEqual(diff_res.status_code, 200)
        self.assertIn("-    return 'hi'", diff_res.json()["files"][0]["unified_diff"])

        # Re-validate with project tests requested -> truthful unsupported + prepared_with_warnings
        val_res = self.user_a.post(
            f"/api/contributions/{prep_id}/validate",
            json={"run_project_tests": True},
        )
        self.assertEqual(val_res.status_code, 200)
        self.assertEqual(val_res.json()["overall_status"], "prepared_with_warnings")

        # Ephemeral workspace is automatically cleaned up after prepare/validate
        ws_dir = resolve_workspace_dir(ws_key)
        self.assertFalse(ws_dir.exists())
        self.assertEqual(prep["workspace_status"], "cleaned")
        del_res = self.user_a.delete(f"/api/contributions/{prep_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertFalse(ws_dir.exists())
        self.assertEqual(self.user_a.get(f"/api/contributions/{prep_id}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
