"""Tests for GitHub rate-limit visibility, short-TTL caching, and rate-limiter ordering.

Zero live GitHub or Gemini API requests are made.
"""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend import database, suggestion_router
from backend.ai_router import PerUserRateLimiter
from backend.code_suggestion_service import CodeSuggestionProvider
from backend.github_service import (
    GitHubRateLimitError,
    GitHubServiceError,
    ShortTTLCache,
    clear_github_caches,
    fetch_repository_languages,
    fetch_repository_metadata,
    fetch_repository_readme,
)
from backend.issue_finder import fetch_issue_by_number
from backend.main import app


class _DummyProvider(CodeSuggestionProvider):
    name = "gemini"
    model = "mock-model"

    async def generate_suggestions(self, **kwargs):
        raise AssertionError("Provider should not be called when rate-limited.")


class GitHubRateLimitAndCacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        clear_github_caches()

    def tearDown(self) -> None:
        clear_github_caches()

    async def test_rate_limit_headers_logged_sanitized_without_query_or_secrets(self) -> None:
        reset_ts = 1798251300
        secret_token = "SECRET_BEARER_TOKEN_12345"

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                403,
                headers={
                    "X-RateLimit-Limit": "60",
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_ts),
                },
                json={"message": "API rate limit exceeded"},
                request=httpx.Request(
                    "GET",
                    "https://api.github.com/repos/org/demo?token=" + secret_token,
                    headers={"Authorization": f"Bearer {secret_token}"},
                ),
            )

        with self.assertLogs("backend.github_service", level="WARNING") as cm:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                with self.assertRaises(GitHubRateLimitError) as ctx:
                    await fetch_repository_metadata(c, "org", "demo")

        err = ctx.exception
        self.assertEqual(err.status_code, 429)
        self.assertEqual(err.limit, 60)
        self.assertEqual(err.remaining, 0)
        self.assertEqual(err.reset_at, reset_ts)
        self.assertIn("UTC", err.message)
        self.assertIn(str(reset_ts), err.message)

        logs = "\n".join(cm.output)
        self.assertIn("endpoint=/repos/org/demo", logs)
        self.assertIn("limit=60", logs)
        self.assertIn("remaining=0", logs)
        self.assertIn(f"reset_at={reset_ts}", logs)
        self.assertNotIn(secret_token, logs)
        self.assertNotIn("?token=", logs)

    def test_short_ttl_cache_bounds_expiration_and_deepcopy(self) -> None:
        cache = ShortTTLCache(ttl_seconds=1, max_entries=2)
        cache.set(("a",), {"v": 1})
        cache.set(("b",), {"v": 2})

        hit, val = cache.get(("a",))
        self.assertTrue(hit)
        val["v"] = 999  # mutating returned copy must not mutate cache
        hit2, val2 = cache.get(("a",))
        self.assertTrue(hit2)
        self.assertEqual(val2["v"], 1)

        # Adding 'c' evicts LRU ('b' because 'a' was just accessed)
        cache.set(("c",), {"v": 3})
        self.assertEqual(cache.get(("b",)), (False, None))
        self.assertTrue(cache.get(("a",))[0])
        self.assertTrue(cache.get(("c",))[0])

        # Verify TTL expiration
        time.sleep(1.05)
        self.assertEqual(cache.get(("a",)), (False, None))

    async def test_metadata_languages_readme_cached_and_errors_excluded(self) -> None:
        counts = {"meta": 0, "lang": 0, "readme": 0}
        fail_next = {"meta": True}

        def handler(req: httpx.Request) -> httpx.Response:
            path = req.url.path
            if path.endswith("/languages"):
                counts["lang"] += 1
                return httpx.Response(200, json={"Python": 500})
            if path.endswith("/readme"):
                counts["readme"] += 1
                return httpx.Response(404, json={"message": "Not Found"})
            counts["meta"] += 1
            if fail_next["meta"]:
                fail_next["meta"] = False
                return httpx.Response(500, json={"message": "Server error"})
            return httpx.Response(200, json={"name": "demo", "default_branch": "main"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            # Failed response must NOT be cached
            with self.assertRaises(GitHubServiceError):
                await fetch_repository_metadata(c, "org", "demo")
            self.assertEqual(counts["meta"], 1)

            # Retry succeeds and populates cache
            meta1 = await fetch_repository_metadata(c, "org", "demo")
            meta2 = await fetch_repository_metadata(c, "ORG", "DEMO")
            self.assertEqual(meta1["default_branch"], "main")
            self.assertEqual(meta2["default_branch"], "main")
            self.assertEqual(counts["meta"], 2)

            # Languages cached
            await fetch_repository_languages(c, "org", "demo")
            await fetch_repository_languages(c, "org", "demo")
            self.assertEqual(counts["lang"], 1)

            # Missing README (404) cached as None
            r1 = await fetch_repository_readme(c, "org", "demo")
            r2 = await fetch_repository_readme(c, "org", "demo")
            self.assertIsNone(r1)
            self.assertIsNone(r2)
            self.assertEqual(counts["readme"], 1)

    async def test_fetch_issue_by_number_caches_valid_issue_and_excludes_errors(self) -> None:
        calls = 0

        class _FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def get(self, url: str):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return httpx.Response(
                        429,
                        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Limit": "60"},
                        request=httpx.Request("GET", url),
                    )
                return httpx.Response(
                    200,
                    json={
                        "number": 42,
                        "title": "Fix bug",
                        "body": "Details",
                        "labels": [{"name": "bug"}],
                        "html_url": "https://github.com/org/demo/issues/42",
                        "created_at": "2026-12-01T00:00:00Z",
                        "updated_at": "2026-12-25T12:00:00Z",
                        "comments": 2,
                        "state": "open",
                    },
                    request=httpx.Request("GET", url),
                )

        with patch("backend.issue_finder.httpx.AsyncClient", return_value=_FakeClient()):
            with self.assertRaises(GitHubRateLimitError):
                await fetch_issue_by_number("org", "demo", 42)
            self.assertEqual(calls, 1)

            first = await fetch_issue_by_number("org", "demo", 42)
            second = await fetch_issue_by_number("ORG", "DEMO", 42)
            self.assertEqual(calls, 2)
            self.assertEqual(first["updated_at"], "2026-12-25T12:00:00Z")
            self.assertEqual(second["updated_at"], "2026-12-25T12:00:00Z")


class SuggestionRateLimiterOrderingTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_github_caches()
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()

        self._orig_limiter = suggestion_router._suggestion_rate_limiter
        suggestion_router._suggestion_rate_limiter = PerUserRateLimiter(per_minute=1, per_hour=10)

        self.user_a = TestClient(app)
        self.assertEqual(
            self.user_a.post(
                "/api/auth/register",
                json={
                    "full_name": "Rate Limit User",
                    "email": "rl_user@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "terms_accepted": True,
                },
            ).status_code,
            201,
        )

    def tearDown(self) -> None:
        suggestion_router._suggestion_rate_limiter = self._orig_limiter
        clear_github_caches()

    def test_local_rate_limit_rejects_before_github_api_calls(self) -> None:
        # Exhaust user_a's 1/min allowance directly
        me_id = self.user_a.get("/api/auth/me").json()["id"]
        suggestion_router._suggestion_rate_limiter.check_and_record(me_id)

        issue_mock = AsyncMock(side_effect=AssertionError("GitHub should NOT be called"))
        meta_mock = AsyncMock(side_effect=AssertionError("GitHub should NOT be called"))

        with patch("backend.suggestion_router.get_code_suggestion_provider", return_value=_DummyProvider()), \
             patch("backend.suggestion_router.fetch_issue_by_number", new=issue_mock), \
             patch("backend.suggestion_router.fetch_repository_metadata", new=meta_mock):
            res = self.user_a.post(
                "/api/suggestions/generate",
                json={"owner": "org", "repo": "demo", "issue_number": 1, "file_paths": ["src/app.py"]},
            )

        self.assertEqual(res.status_code, 429)
        issue_mock.assert_not_awaited()
        meta_mock.assert_not_awaited()

    def test_github_429_propagates_reset_header_to_frontend(self) -> None:
        reset_ts = 1798251300
        rate_err = GitHubRateLimitError(
            f"GitHub API rate limit exceeded. Rate limit resets at Unix timestamp {reset_ts}.",
            limit=60,
            remaining=0,
            reset_at=reset_ts,
        )
        with patch("backend.suggestion_router.get_code_suggestion_provider", return_value=_DummyProvider()), \
             patch("backend.suggestion_router.fetch_issue_by_number", new=AsyncMock(side_effect=rate_err)):
            res = self.user_a.post(
                "/api/suggestions/generate",
                json={"owner": "org", "repo": "demo", "issue_number": 1, "file_paths": ["src/app.py"]},
            )

        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.headers.get("X-RateLimit-Reset"), str(reset_ts))
        self.assertIn(str(reset_ts), res.json()["detail"])


if __name__ == "__main__":
    unittest.main()
