"""Unit tests for Phase 7 Stage 2: SQLite suggestion tables & strict Pydantic schemas.

Uses an isolated temporary SQLite database file so real user data is never touched.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from backend import database
from backend.repo_content_service import MAX_FILE_SIZE_BYTES
from backend.suggestion_schemas import (
    AIProposalPayload,
    GenerateSuggestionsRequest,
    ProposedFileChange,
    SuggestionDecisionRequest,
    compute_approval_sha256,
    compute_unified_diff,
)

SHA_A = "a" * 40
BLOB_1 = "1" * 40


class SuggestionSchemasTests(unittest.TestCase):
    def test_generate_request_validates_and_forbids_extra_fields(self) -> None:
        req = GenerateSuggestionsRequest(
            owner="microsoft",
            repo="vscode",
            issue_number=108757,
            file_paths=["src/app.ts", "README.md"],
        )
        self.assertEqual(req.file_paths, ["src/app.ts", "README.md"])

        # Rejects client-supplied issue body/content or user_id
        with self.assertRaises(ValidationError):
            GenerateSuggestionsRequest(
                owner="microsoft",
                repo="vscode",
                issue_number=1,
                file_paths=["src/app.ts"],
                user_id=999,
            )

        # Rejects traversal, sensitive, binary, duplicate, and >3 files
        for bad_paths in (
            [],
            ["../secret.py"],
            [".env"],
            ["assets/logo.png"],
            ["src/a.py", "src/a.py"],
            ["a.py", "b.py", "c.py", "d.py"],
        ):
            with self.subTest(bad_paths=bad_paths):
                with self.assertRaises(ValidationError):
                    GenerateSuggestionsRequest(
                        owner="org",
                        repo="repo",
                        issue_number=1,
                        file_paths=bad_paths,
                    )

    def test_proposed_file_change_blocks_delete_and_oversized(self) -> None:
        with self.assertRaises(ValidationError):
            ProposedFileChange(
                file_path="src/app.py",
                change_type="delete",
                proposed_content="",
                explanation="Remove file",
                rationale="Cleanup",
            )

        with self.assertRaises(ValidationError):
            ProposedFileChange(
                file_path="src/app.py",
                change_type="modify",
                proposed_content="x" * (MAX_FILE_SIZE_BYTES + 1),
                explanation="Too big",
                rationale="Test",
            )

        ok = AIProposalPayload(
            overall_summary="Fix edge case.",
            limitations="Only 1 file inspected.",
            suggestions=[
                ProposedFileChange(
                    file_path="src/app.py",
                    change_type="modify",
                    proposed_content="print('fixed')\n",
                    explanation="Use clearer message.",
                    rationale="Matches issue requirement.",
                )
            ],
        )
        self.assertEqual(ok.suggestions[0].change_type, "modify")

    def test_decision_request_validation(self) -> None:
        d = SuggestionDecisionRequest(
            decision="approved",
            decision_note="  Looks good!  ",
            confirm_base_commit_sha=SHA_A.upper(),
        )
        self.assertEqual(d.decision, "approved")
        self.assertEqual(d.decision_note, "Looks good!")
        self.assertEqual(d.confirm_base_commit_sha, SHA_A)

        with self.assertRaises(ValidationError):
            SuggestionDecisionRequest(decision="pending")

        with self.assertRaises(ValidationError):
            SuggestionDecisionRequest(decision="approved", decision_note="x" * 501)

        with self.assertRaises(ValidationError):
            SuggestionDecisionRequest(decision="approved", proposed_content="tampered")

    def test_unified_diff_and_approval_sha256(self) -> None:
        diff = compute_unified_diff(
            "src/app.py",
            "print('old')\r\n",
            "print('new')\n",
            "modify",
        )
        self.assertIn("--- a/src/app.py", diff)
        self.assertIn("+++ b/src/app.py", diff)
        self.assertIn("-print('old')", diff)
        self.assertIn("+print('new')", diff)

        create_diff = compute_unified_diff("src/new.py", None, "x = 1\n", "create")
        self.assertIn("--- /dev/null", create_diff)
        self.assertIn("+++ b/src/new.py", create_diff)

        # No-op modify must raise
        with self.assertRaises(ValueError):
            compute_unified_diff("src/app.py", "x = 1\n", "x = 1\r\n", "modify")

        h1 = compute_approval_sha256(
            base_commit_sha=SHA_A,
            file_path="src/app.py",
            original_blob_sha=BLOB_1,
            proposed_content="x = 1\r\n",
        )
        h2 = compute_approval_sha256(
            base_commit_sha=SHA_A,
            file_path="src/app.py",
            original_blob_sha=BLOB_1,
            proposed_content="x = 1\n",
        )
        self.assertEqual(len(h1), 64)
        self.assertEqual(h1, h2)


class SuggestionDatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._db_file = Path(self._tmpdir.name) / "test_firstpr.db"
        database.reset_engine(f"sqlite+pysqlite:///{self._db_file.as_posix()}", app_env="test")

    def tearDown(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        self._tmpdir.cleanup()

    def test_tables_created_preserving_existing_data_and_constraints(self) -> None:
        # Simulate pre-Phase-7 database with existing user + saved repo
        database.init_db()
        conn = sqlite3.connect(str(self._db_file))
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            "INSERT INTO users (full_name, email, password_hash, terms_accepted, created_at) VALUES (?, ?, ?, 1, ?)",
            ("Existing User", "existing@example.com", "hash", "2026-01-01T00:00:00Z"),
        )
        user_id = conn.execute("SELECT id FROM users WHERE email = 'existing@example.com'").fetchone()[0]
        conn.execute(
            "INSERT INTO saved_repositories (user_id, owner, repo, html_url, description, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, "org", "repo", "https://github.com/org/repo", "Desc", "2026-01-01T00:00:00Z"),
        )
        conn.commit()
        conn.close()

        # Re-run init_db() — idempotent and preserves existing records
        database.init_db()
        conn = sqlite3.connect(str(self._db_file))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")

        saved_count = conn.execute("SELECT COUNT(*) FROM saved_repositories WHERE user_id = ?", (user_id,)).fetchone()[0]
        self.assertEqual(saved_count, 1)

        # Insert valid session + suggestion
        cur = conn.execute(
            """
            INSERT INTO suggestion_sessions (
                user_id, owner, repo, issue_number, issue_title, issue_updated_at,
                base_ref, base_commit_sha, overall_summary, limitations, provider, model, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, "org", "repo", 42, "Fix bug", "2026-01-01", "main", SHA_A, "Summary", "Limits", "gemini", "m", "2026-01-01"),
        )
        session_id = cur.lastrowid

        conn.execute(
            """
            INSERT INTO code_suggestions (
                session_id, user_id, file_path, change_type, original_blob_sha,
                original_content, proposed_content, unified_diff, explanation, rationale, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, user_id, "src/app.py", "modify", BLOB_1, "old\n", "new\n", "--- a\n+++ b\n", "Exp", "Rat", "2026-01-01"),
        )
        conn.commit()

        # Verify CHECK constraint blocks change_type='delete'
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO code_suggestions (
                    session_id, user_id, file_path, change_type, proposed_content,
                    unified_diff, explanation, rationale, created_at
                ) VALUES (?, ?, ?, 'delete', '', '', 'e', 'r', '2026-01-01')
                """,
                (session_id, user_id, "src/other.py"),
            )

        # Verify CHECK constraint blocks invalid status
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE code_suggestions SET status = 'applied' WHERE session_id = ?",
                (session_id,),
            )

        # Verify UNIQUE (session_id, file_path)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO code_suggestions (
                    session_id, user_id, file_path, change_type, proposed_content,
                    unified_diff, explanation, rationale, created_at
                ) VALUES (?, ?, ?, 'create', 'x', 'd', 'e', 'r', '2026-01-01')
                """,
                (session_id, user_id, "src/app.py"),
            )

        # Verify FK cascade deletes suggestions when user is deleted
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM suggestion_sessions").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM code_suggestions").fetchone()[0], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
