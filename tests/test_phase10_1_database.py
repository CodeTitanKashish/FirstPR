"""Phase 10.1 tests: SQLAlchemy 2 Core, Alembic, environment safety, and PG rejection of SQLite."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import insert, inspect, select
from sqlalchemy.exc import IntegrityError

from backend.config import resolve_database_url
from backend.database import (
    assert_test_database_safe,
    code_suggestions,
    create_db_engine,
    metadata,
    redact_database_url,
    suggestion_sessions,
    users,
)


class Phase101DatabaseFoundationTests(unittest.TestCase):
    def test_production_rejects_missing_database_url(self) -> None:
        with self.assertRaises(RuntimeError) as ctx:
            resolve_database_url(app_env="production", raw_url="")
        self.assertIn("DATABASE_URL is required", str(ctx.exception))

    def test_production_rejects_sqlite(self) -> None:
        for url in ("sqlite:///:memory:", "sqlite+pysqlite:///local.db", "sqlite:///backend/firstpr.db"):
            with self.subTest(url=url):
                with self.assertRaises(RuntimeError) as ctx:
                    resolve_database_url(app_env="production", raw_url=url)
                self.assertIn("SQLite is strictly prohibited", str(ctx.exception))

    def test_staging_requires_database_url(self) -> None:
        with self.assertRaises(RuntimeError):
            resolve_database_url(app_env="staging", raw_url="")

    def test_dev_and_test_default_to_in_memory_sqlite(self) -> None:
        self.assertEqual(resolve_database_url(app_env="development", raw_url=""), "sqlite+pysqlite:///:memory:")
        self.assertEqual(resolve_database_url(app_env="test", raw_url=""), "sqlite+pysqlite:///:memory:")

    def test_test_guard_blocks_production_env_and_prod_url(self) -> None:
        with self.assertRaises(RuntimeError):
            assert_test_database_safe("sqlite+pysqlite:///:memory:", app_env="production")
        with self.assertRaises(RuntimeError):
            assert_test_database_safe("postgresql://user:secret@prod-db.example.com/firstpr", app_env="test")

    def test_redact_database_url_hides_password(self) -> None:
        redacted = redact_database_url("postgresql+psycopg://admin:SuperSecretPass@db.host/firstpr")
        self.assertNotIn("SuperSecretPass", redacted)
        self.assertIn("***", redacted)

    def test_foreign_key_cascade_and_rollback(self) -> None:
        eng = create_db_engine("sqlite+pysqlite:///:memory:", app_env="test")
        metadata.create_all(eng)
        try:
            with eng.connect() as conn:
                res = conn.execute(
                    insert(users).values(
                        full_name="Test User",
                        email="fk_test@example.com",
                        password_hash="hash",
                        terms_accepted=1,
                        created_at="2026-12-26T00:00:00Z",
                    )
                )
                uid = int(res.inserted_primary_key[0])
                conn.commit()

                # Rollback leaves no row behind
                conn.execute(
                    insert(suggestion_sessions).values(
                        user_id=uid,
                        owner="org",
                        repo="demo",
                        issue_number=1,
                        issue_title="T",
                        issue_updated_at="2026-12-26T00:00:00Z",
                        base_ref="main",
                        base_commit_sha="a" * 40,
                        overall_summary="S",
                        limitations="L",
                        provider="gemini",
                        model="mock",
                        created_at="2026-12-26T00:00:00Z",
                    )
                )
                conn.rollback()
                self.assertEqual(conn.execute(select(suggestion_sessions)).all(), [])

                # Committed session cascades on user delete
                s_res = conn.execute(
                    insert(suggestion_sessions).values(
                        user_id=uid,
                        owner="org",
                        repo="demo",
                        issue_number=2,
                        issue_title="T2",
                        issue_updated_at="2026-12-26T00:00:00Z",
                        base_ref="main",
                        base_commit_sha="a" * 40,
                        overall_summary="S",
                        limitations="L",
                        provider="gemini",
                        model="mock",
                        created_at="2026-12-26T00:00:00Z",
                    )
                )
                sid = int(s_res.inserted_primary_key[0])
                conn.execute(
                    insert(code_suggestions).values(
                        session_id=sid,
                        user_id=uid,
                        file_path="src/a.py",
                        change_type="modify",
                        original_blob_sha="1" * 40,
                        original_content="x=1\n",
                        proposed_content="x=2\n",
                        unified_diff="",
                        explanation="E",
                        rationale="R",
                        status="pending",
                        created_at="2026-12-26T00:00:00Z",
                    )
                )
                conn.commit()

                # Check constraint rejects 'delete' change_type
                with self.assertRaises(IntegrityError):
                    conn.execute(
                        insert(code_suggestions).values(
                            session_id=sid,
                            user_id=uid,
                            file_path="src/b.py",
                            change_type="delete",
                            original_blob_sha="1" * 40,
                            original_content="x=1\n",
                            proposed_content="",
                            unified_diff="",
                            explanation="E",
                            rationale="R",
                            status="pending",
                            created_at="2026-12-26T00:00:00Z",
                        )
                    )
                conn.rollback()

                # Deleting user cascades to sessions & suggestions
                conn.execute(users.delete().where(users.c.id == uid))
                conn.commit()
                self.assertEqual(conn.execute(select(suggestion_sessions)).all(), [])
                self.assertEqual(conn.execute(select(code_suggestions)).all(), [])
        finally:
            eng.dispose()

    def test_alembic_initial_migration_upgrade_and_downgrade(self) -> None:
        alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
        cfg = Config(str(alembic_ini))
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "alembic_test.db"
            cfg.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_file.as_posix()}")

            command.upgrade(cfg, "head")
            eng = create_db_engine(f"sqlite+pysqlite:///{db_file.as_posix()}", app_env="test")
            try:
                tables = set(inspect(eng).get_table_names())
                expected = {
                    "users",
                    "sessions",
                    "saved_repositories",
                    "bookmarked_issues",
                    "suggestion_sessions",
                    "code_suggestions",
                    "contribution_preparations",
                    "contribution_prepared_files",
                    "contribution_validation_checks",
                    "pr_preparations",
                }
                self.assertTrue(expected.issubset(tables))
            finally:
                eng.dispose()

            command.downgrade(cfg, "base")
            eng2 = create_db_engine(f"sqlite+pysqlite:///{db_file.as_posix()}", app_env="test")
            try:
                remaining = set(inspect(eng2).get_table_names()) - {"alembic_version"}
                self.assertEqual(remaining, set())
            finally:
                eng2.dispose()


if __name__ == "__main__":
    unittest.main()
