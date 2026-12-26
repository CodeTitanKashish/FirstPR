"""Comprehensive mocked tests for Phase 9 Pull Request Preparation & Review.

Uses an isolated temporary SQLite database, real isolated temp workspace files,
and mocked GitHub API calls. Zero live GitHub or Gemini requests are made.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from sqlalchemy import insert

from backend import database
from backend.contribution_service import (
    cleanup_workspace,
    generate_workspace_key,
    materialize_workspace,
    resolve_workspace_dir,
)
from backend.github_service import GitHubNetworkError, GitHubRateLimitError
from backend.main import app
from backend.pr_service import (
    compute_package_sha256,
    generate_branch_name,
    generate_pr_body,
    generate_pr_title,
    validate_branch_name,
)
from backend.repo_content_service import (
    RepoContextBundle,
    RepoFileContent,
    RepoTreeEntry,
    RepoTreeResult,
)
from backend.suggestion_schemas import compute_approval_sha256, compute_unified_diff

SHA_A = "a" * 40
SHA_B = "b" * 40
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


class Phase9ServiceUnitTests(unittest.TestCase):
    def test_branch_name_validation_and_generation(self) -> None:
        self.assertEqual(
            generate_branch_name(123, "Improve Error Handling!"),
            "firstpr/issue-123-improve-error-handling",
        )
        self.assertEqual(validate_branch_name("firstpr/fix_bug-1.0"), "firstpr/fix_bug-1.0")

        invalid_names = [
            "",
            "has space",
            "bad..name",
            "bad//name",
            "bad@{ref}",
            "bad;rm -rf /",
            "bad$(cmd)",
            "bad|pipe",
            "/leading-slash",
            "trailing-slash/",
            ".leading-dot",
            "trailing-dot.",
            "branch.lock",
            "ctrl\nchar",
        ]
        for bad in invalid_names:
            with self.subTest(branch=bad):
                with self.assertRaises(ValueError):
                    validate_branch_name(bad)

    def test_deterministic_package_sha256_is_order_independent(self) -> None:
        files_a = [
            {"file_path": "b.py", "approved_content_sha256": "2" * 64},
            {"file_path": "a.py", "approved_content_sha256": "1" * 64},
        ]
        files_b = list(reversed(files_a))
        kwargs = dict(
            preparation_id=1,
            owner="org",
            repo="demo",
            issue_number=7,
            base_ref="main",
            base_commit_sha=SHA_A,
            proposed_branch_name="firstpr/issue-7-fix",
            pr_title="Fix #7: Example",
            pr_body="Closes #7",
        )
        h1 = compute_package_sha256(files=files_a, **kwargs)
        h2 = compute_package_sha256(files=files_b, **kwargs)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

        # Changing any bound field changes the hash
        h3 = compute_package_sha256(files=files_a, **{**kwargs, "pr_title": "Tampered"})
        self.assertNotEqual(h1, h3)

    def test_generated_body_is_grounded_and_closes_issue(self) -> None:
        body = generate_pr_body(
            owner="org",
            repo="demo",
            issue_number=42,
            issue_title="Fix crash",
            base_ref="main",
            base_commit_sha=SHA_A,
            files=[{"file_path": "src/app.py", "change_type": "modify", "lines_added": 2, "lines_removed": 1}],
            validation_checks=[{"check_name": "syntax_check", "file_path": "src/app.py", "status": "passed", "message": "OK"}],
        )
        self.assertIn("Closes #42", body)
        self.assertIn("not run automatically", body)
        self.assertIn("`src/app.py`", body)
        self.assertEqual(generate_pr_title(42, "Fix crash"), "Fix #42: Fix crash")


class Phase9RouterIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()

        self._ws_keys: list[str] = []

        self.guest = TestClient(app)
        self.user_a = TestClient(app)
        self.user_b = TestClient(app)

        for client, email in (
            (self.user_a, "p9_a@example.com"),
            (self.user_b, "p9_b@example.com"),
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
        self._seed_verified_and_failed_preparations()

    def tearDown(self) -> None:
        for k in self._ws_keys:
            cleanup_workspace(k)

    def _seed_verified_and_failed_preparations(self) -> None:
        orig = "def greet():\n    return 'hi'\n"
        self.prop = "def greet():\n    return 'hello'\n"
        diff = compute_unified_diff("src/app.py", orig, self.prop, "modify")
        self.approved_hash = compute_approval_sha256(
            base_commit_sha=SHA_A,
            file_path="src/app.py",
            original_blob_sha=BLOB_1,
            proposed_content=self.prop,
        )

        self.ws_key = generate_workspace_key()
        self._ws_keys.append(self.ws_key)
        materialize_workspace(self.ws_key, [{"file_path": "src/app.py", "proposed_content": self.prop}])

        with database.get_engine().connect() as conn:
            cur_s = conn.execute(
                insert(database.suggestion_sessions).values(
                    user_id=self.user_a_id,
                    owner="org",
                    repo="demo",
                    issue_number=10,
                    issue_title="Improve greeting",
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
            sess_id = int(cur_s.inserted_primary_key[0])

            cur_cs = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=sess_id,
                    user_id=self.user_a_id,
                    file_path="src/app.py",
                    change_type="modify",
                    original_blob_sha=BLOB_1,
                    original_content=orig,
                    proposed_content=self.prop,
                    unified_diff=diff,
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="approved",
                    decided_at="2026-12-25T01:00:00Z",
                    approved_content_sha256=self.approved_hash,
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            sug_id = int(cur_cs.inserted_primary_key[0])

            cur_p = conn.execute(
                insert(database.contribution_preparations).values(
                    user_id=self.user_a_id,
                    session_id=sess_id,
                    owner="org",
                    repo="demo",
                    issue_number=10,
                    issue_title="Improve greeting",
                    base_ref="main",
                    base_commit_sha=SHA_A,
                    workspace_key=self.ws_key,
                    workspace_status="active",
                    overall_status="prepared",
                    approval_verified=1,
                    snapshot_verified=1,
                    workspace_isolated=1,
                    original_repo_preserved=1,
                    warnings_json="[]",
                    created_at="2026-12-25T02:00:00Z",
                    updated_at="2026-12-25T02:00:00Z",
                )
            )
            self.eligible_prep_id = int(cur_p.inserted_primary_key[0])

            conn.execute(
                insert(database.contribution_prepared_files).values(
                    preparation_id=self.eligible_prep_id,
                    suggestion_id=sug_id,
                    user_id=self.user_a_id,
                    file_path="src/app.py",
                    change_type="modify",
                    original_blob_sha=BLOB_1,
                    approved_content_sha256=self.approved_hash,
                    original_content=orig,
                    proposed_content=self.prop,
                    unified_diff=diff,
                    lines_added=1,
                    lines_removed=1,
                    size_bytes=len(self.prop.encode("utf-8")),
                    created_at="2026-12-25T02:00:00Z",
                )
            )

            conn.execute(
                insert(database.contribution_validation_checks).values(
                    preparation_id=self.eligible_prep_id,
                    user_id=self.user_a_id,
                    check_name="syntax_check",
                    category="syntax",
                    file_path="src/app.py",
                    status="passed",
                    message="Python syntax OK",
                    duration_ms=1,
                    executed_at="2026-12-25T02:00:00Z",
                )
            )

            failed_ws = generate_workspace_key()
            cur_f = conn.execute(
                insert(database.contribution_preparations).values(
                    user_id=self.user_a_id,
                    session_id=sess_id,
                    owner="org",
                    repo="demo",
                    issue_number=10,
                    issue_title="Failed prep",
                    base_ref="main",
                    base_commit_sha=SHA_A,
                    workspace_key=failed_ws,
                    workspace_status="active",
                    overall_status="failed",
                    approval_verified=1,
                    snapshot_verified=1,
                    workspace_isolated=1,
                    original_repo_preserved=1,
                    warnings_json="[]",
                    created_at="2026-12-25T02:00:00Z",
                    updated_at="2026-12-25T02:00:00Z",
                )
            )
            self.failed_prep_id = int(cur_f.inserted_primary_key[0])

            self.create_ws_key = generate_workspace_key()
            self._ws_keys.append(self.create_ws_key)
            new_prop = "x = 1\n"
            new_diff = compute_unified_diff("src/new.py", None, new_prop, "create")
            new_hash = compute_approval_sha256(
                base_commit_sha=SHA_A,
                file_path="src/new.py",
                original_blob_sha=None,
                proposed_content=new_prop,
            )
            materialize_workspace(self.create_ws_key, [{"file_path": "src/new.py", "proposed_content": new_prop}])
            cur_cs2 = conn.execute(
                insert(database.code_suggestions).values(
                    session_id=sess_id,
                    user_id=self.user_a_id,
                    file_path="src/new.py",
                    change_type="create",
                    original_blob_sha=None,
                    original_content=None,
                    proposed_content=new_prop,
                    unified_diff=new_diff,
                    explanation="E",
                    rationale="R",
                    risks_json="[]",
                    test_guidance_json="[]",
                    status="approved",
                    decided_at="2026-12-25T01:00:00Z",
                    approved_content_sha256=new_hash,
                    created_at="2026-12-25T00:00:00Z",
                )
            )
            sug2_id = int(cur_cs2.inserted_primary_key[0])
            cur_pc = conn.execute(
                insert(database.contribution_preparations).values(
                    user_id=self.user_a_id,
                    session_id=sess_id,
                    owner="org",
                    repo="demo",
                    issue_number=10,
                    issue_title="Add new file",
                    base_ref="main",
                    base_commit_sha=SHA_A,
                    workspace_key=self.create_ws_key,
                    workspace_status="active",
                    overall_status="prepared",
                    approval_verified=1,
                    snapshot_verified=1,
                    workspace_isolated=1,
                    original_repo_preserved=1,
                    warnings_json="[]",
                    created_at="2026-12-25T02:00:00Z",
                    updated_at="2026-12-25T02:00:00Z",
                )
            )
            self.create_prep_id = int(cur_pc.inserted_primary_key[0])
            conn.execute(
                insert(database.contribution_prepared_files).values(
                    preparation_id=self.create_prep_id,
                    suggestion_id=sug2_id,
                    user_id=self.user_a_id,
                    file_path="src/new.py",
                    change_type="create",
                    original_blob_sha=None,
                    approved_content_sha256=new_hash,
                    original_content=None,
                    proposed_content=new_prop,
                    unified_diff=new_diff,
                    lines_added=1,
                    lines_removed=0,
                    size_bytes=len(new_prop.encode("utf-8")),
                    created_at="2026-12-25T02:00:00Z",
                )
            )
            conn.commit()

    def _fresh_bundle(self, blob_sha: str = BLOB_1) -> RepoContextBundle:
        return RepoContextBundle(
            owner="org",
            repo="demo",
            repository="org/demo",
            commit_sha=SHA_A,
            files=[_make_remote_file("src/app.py", "def greet():\n    return 'hi'\n", blob_sha)],
            total_bytes=28,
        )

    def test_guest_restricted_on_all_pr_endpoints(self) -> None:
        self.assertEqual(self.guest.get("/api/pr-preparations/eligible").status_code, 401)
        self.assertEqual(self.guest.post("/api/pr-preparations/", json={"preparation_id": 1}).status_code, 401)
        self.assertEqual(self.guest.get("/api/pr-preparations/").status_code, 401)
        self.assertEqual(self.guest.get("/api/pr-preparations/1").status_code, 401)
        self.assertEqual(self.guest.patch("/api/pr-preparations/1", json={"pr_title": "X"}).status_code, 401)
        self.assertEqual(
            self.guest.post("/api/pr-preparations/1/decision", json={"decision": "approved", "confirm_package_sha256": "a" * 64}).status_code,
            401,
        )
        self.assertEqual(self.guest.delete("/api/pr-preparations/1").status_code, 401)

    def test_eligibility_filtering_and_cross_user_isolation(self) -> None:
        a_elig = self.user_a.get("/api/pr-preparations/eligible").json()
        ids = {item["id"] for item in a_elig}
        self.assertIn(self.eligible_prep_id, ids)
        self.assertNotIn(self.failed_prep_id, ids)
        self.assertEqual(self.user_b.get("/api/pr-preparations/eligible").json(), [])

        # Reject failed parent preparation
        r_fail = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.failed_prep_id})
        self.assertEqual(r_fail.status_code, 409)

        # Reject cross-user preparation
        r_cross = self.user_b.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(r_cross.status_code, 404)

    def test_mandatory_remote_verification_failures_create_zero_packages(self) -> None:
        # Commit SHA mismatch
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(return_value=SHA_B)):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(r.status_code, 409)

        # Blob SHA mismatch
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(return_value=SHA_A)), \
             patch("backend.pr_router.fetch_files_for_context", new=AsyncMock(return_value=self._fresh_bundle(BLOB_2))):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(r.status_code, 409)

        # GitHub rate limit
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(side_effect=GitHubRateLimitError("Rate limit"))):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(r.status_code, 429)

        # GitHub network failure
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(side_effect=GitHubNetworkError("Down", status_code=502))):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(r.status_code, 502)

        # Create truncated tree & collision
        truncated = RepoTreeResult(owner="org", repo="demo", repository="org/demo", commit_sha=SHA_A, truncated=True, entries=[], total_entries=0)
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(return_value=SHA_A)), \
             patch("backend.pr_router.fetch_repository_tree", new=AsyncMock(return_value=truncated)):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.create_prep_id})
        self.assertEqual(r.status_code, 409)

        collision = RepoTreeResult(
            owner="org", repo="demo", repository="org/demo", commit_sha=SHA_A, truncated=False,
            entries=[RepoTreeEntry(path="src/new.py", name="new.py", entry_type="file", size_bytes=6, blob_sha=BLOB_1, selectable=True)],
            total_entries=1,
        )
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(return_value=SHA_A)), \
             patch("backend.pr_router.fetch_repository_tree", new=AsyncMock(return_value=collision)):
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.create_prep_id})
        self.assertEqual(r.status_code, 409)

        # Zero packages created across all failure modes
        self.assertEqual(len(self.user_a.get("/api/pr-preparations/").json()), 0)

    def test_workspace_file_tampering_blocks_package_creation(self) -> None:
        from sqlalchemy import update

        # Tampering durable stored proposed content breaks approval SHA-256 verification.
        with database.get_engine().begin() as conn:
            conn.execute(
                update(database.contribution_prepared_files)
                .where(database.contribution_prepared_files.c.preparation_id == self.eligible_prep_id)
                .values(proposed_content="tampered = True\n")
            )
        try:
            r = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
            self.assertEqual(r.status_code, 409)
            self.assertIn("mismatch", r.json()["detail"]["message"].lower())
        finally:
            with database.get_engine().begin() as conn:
                conn.execute(
                    update(database.contribution_prepared_files)
                    .where(database.contribution_prepared_files.c.preparation_id == self.eligible_prep_id)
                    .values(proposed_content=self.prop)
                )

    def test_full_create_edit_approve_immutability_tamper_and_delete(self) -> None:
        with patch("backend.pr_router.resolve_commit_sha", new=AsyncMock(return_value=SHA_A)), \
             patch("backend.pr_router.fetch_files_for_context", new=AsyncMock(return_value=self._fresh_bundle())):
            res = self.user_a.post("/api/pr-preparations/", json={"preparation_id": self.eligible_prep_id})
        self.assertEqual(res.status_code, 201)
        pkg = res.json()
        pr_id = pkg["id"]
        self.assertEqual(pkg["status"], "draft")
        self.assertTrue(pkg["integrity"]["package_hash_valid"])
        self.assertTrue(pkg["integrity"]["workspace_files_verified"])
        self.assertFalse(pkg["integrity"]["github_writes_performed"])

        # Cross-user isolation
        self.assertEqual(self.user_b.get(f"/api/pr-preparations/{pr_id}").status_code, 404)
        self.assertEqual(self.user_b.patch(f"/api/pr-preparations/{pr_id}", json={"pr_title": "Nope"}).status_code, 404)
        self.assertEqual(self.user_b.delete(f"/api/pr-preparations/{pr_id}").status_code, 404)

        # Edit draft recomputes package hash
        old_hash = pkg["package_sha256"]
        upd = self.user_a.patch(
            f"/api/pr-preparations/{pr_id}",
            json={"proposed_branch_name": "firstpr/issue-10-custom", "pr_title": "Fix #10: Custom title"},
        )
        self.assertEqual(upd.status_code, 200)
        new_hash = upd.json()["package_sha256"]
        self.assertNotEqual(old_hash, new_hash)

        # Stale hash confirmation rejected (409)
        bad_dec = self.user_a.post(
            f"/api/pr-preparations/{pr_id}/decision",
            json={"decision": "approved", "confirm_package_sha256": old_hash},
        )
        self.assertEqual(bad_dec.status_code, 409)

        # Approve with exact current hash
        ok_dec = self.user_a.post(
            f"/api/pr-preparations/{pr_id}/decision",
            json={"decision": "approved", "confirm_package_sha256": new_hash, "approval_note": "LGTM"},
        )
        self.assertEqual(ok_dec.status_code, 200)
        self.assertEqual(ok_dec.json()["status"], "approved")
        self.assertEqual(ok_dec.json()["approval_note"], "LGTM")

        # Approved package is immutable (cannot edit or re-decide)
        self.assertEqual(
            self.user_a.patch(f"/api/pr-preparations/{pr_id}", json={"pr_title": "Late edit"}).status_code,
            409,
        )
        self.assertEqual(
            self.user_a.post(
                f"/api/pr-preparations/{pr_id}/decision",
                json={"decision": "rejected", "confirm_package_sha256": new_hash},
            ).status_code,
            409,
        )

        # Delete
        self.assertEqual(self.user_a.delete(f"/api/pr-preparations/{pr_id}").status_code, 200)
        self.assertEqual(self.user_a.get(f"/api/pr-preparations/{pr_id}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
