"""Tests for optional GITHUB_TOKEN auth, secrecy, caching, deduplication, and safe retries.

Zero live GitHub API requests are made.
"""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import patch

import httpx

from backend import github_service, issue_finder, repo_content_service


class GitHubTokenAndRateLimitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        github_service.clear_github_caches()

    def tearDown(self) -> None:
        github_service.clear_github_caches()

    def test_get_github_headers_authenticated_and_unauthenticated_fallback(self) -> None:
        with patch.object(github_service, "GITHUB_TOKEN", ""):
            unauth = github_service.get_github_headers()
            self.assertNotIn("Authorization", unauth)
            self.assertEqual(unauth["Accept"], "application/vnd.github+json")

        fake_token = "ghp_mocked_token_value_for_unit_test_only"
        with patch.object(github_service, "GITHUB_TOKEN", fake_token):
            auth = github_service.get_github_headers()
            self.assertEqual(auth["Authorization"], f"Bearer {fake_token}")
            # Module-level DEFAULT_HEADERS must never be mutated with the token
            self.assertNotIn("Authorization", github_service.DEFAULT_HEADERS)

    async def test_token_scrubbed_from_network_error_messages(self) -> None:
        secret_token = "ghp_secret_network_error_token_999"

        def fail_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"upstream failed with token={secret_token}", request=req)

        with patch.object(github_service, "GITHUB_TOKEN", secret_token), patch.object(
            github_service, "TRANSIENT_RETRY_DELAY_SECONDS", 0.0
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
                with self.assertRaises(github_service.GitHubNetworkError) as ctx:
                    await github_service.fetch_repository_metadata(client, "org", "demo")

        self.assertNotIn(secret_token, ctx.exception.message)
        self.assertIn("[REDACTED]", ctx.exception.message)

    async def test_rate_limit_message_and_retry_after_header_and_no_retry_on_429(self) -> None:
        attempts = 0
        secret_token = "ghp_rate_limit_secret_token_abc"

        def handler(_req: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(
                429,
                headers={
                    "X-RateLimit-Limit": "5000",
                    "X-RateLimit-Remaining": "0",
                    "Retry-After": "120",
                },
                json={"message": "Rate limit exceeded"},
            )

        with patch.object(github_service, "GITHUB_TOKEN", secret_token), patch.object(
            github_service, "TRANSIENT_RETRY_DELAY_SECONDS", 0.0
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(github_service.GitHubRateLimitError) as ctx:
                    await github_service.fetch_repository_metadata(client, "org", "demo")

        self.assertEqual(attempts, 1)  # Must NOT retry 429
        self.assertEqual(ctx.exception.limit, 5000)
        self.assertEqual(ctx.exception.remaining, 0)
        self.assertIsNotNone(ctx.exception.reset_at)
        self.assertIn("authenticated requests", ctx.exception.message)
        self.assertNotIn(secret_token, ctx.exception.message)

    async def test_transient_503_retries_once_and_succeeds(self) -> None:
        attempts = 0

        def handler(_req: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(503, json={"message": "Service Unavailable"})
            return httpx.Response(200, json={"name": "demo", "default_branch": "main"})

        with patch.object(github_service, "TRANSIENT_RETRY_DELAY_SECONDS", 0.0):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                data = await github_service.fetch_repository_metadata(client, "org", "demo")

        self.assertEqual(attempts, 2)
        self.assertEqual(data["default_branch"], "main")

    async def test_concurrent_metadata_requests_are_deduplicated(self) -> None:
        calls = 0

        async def handler(_req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return httpx.Response(200, json={"name": "demo", "default_branch": "main"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            r1, r2, r3 = await asyncio.gather(
                github_service.fetch_repository_metadata(client, "org", "demo"),
                github_service.fetch_repository_metadata(client, "ORG", "DEMO"),
                github_service.fetch_repository_metadata(client, "org", "demo"),
            )

        self.assertEqual(calls, 1)
        self.assertEqual(r1["default_branch"], "main")
        self.assertEqual(r2["default_branch"], "main")
        self.assertEqual(r3["default_branch"], "main")

    async def test_issue_list_is_cached_and_excludes_pull_requests(self) -> None:
        calls = 0

        def handler(_req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(
                200,
                json=[
                    {"number": 1, "title": "Real issue", "labels": [{"name": "good first issue"}], "html_url": "u", "created_at": "c", "updated_at": "u", "comments": 0},
                    {"number": 2, "title": "A PR", "pull_request": {}, "labels": [], "html_url": "u", "created_at": "c", "updated_at": "u", "comments": 0},
                ],
            )

        real_async_client = httpx.AsyncClient

        def fake_client_factory(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_async_client(*args, **kwargs)

        with patch.object(issue_finder.httpx, "AsyncClient", side_effect=fake_client_factory):
            res1 = await issue_finder.find_repository_issues("org", "demo", beginner_friendly=True, per_page=5)
            res2 = await issue_finder.find_repository_issues("ORG", "DEMO", beginner_friendly=True, per_page=5)

        self.assertEqual(calls, 1)
        self.assertEqual(res1["count"], 1)
        self.assertEqual(res1["issues"][0]["number"], 1)
        self.assertEqual(res2["count"], 1)

    async def test_repo_content_service_scrubs_token_on_request_errors(self) -> None:
        secret_token = "ghp_repo_content_secret_token_777"
        sha = "a" * 40

        def fail_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"upstream failed with token={secret_token}", request=req)

        with patch.object(github_service, "GITHUB_TOKEN", secret_token):
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
                with self.assertRaises(github_service.GitHubNetworkError) as ctx_sha:
                    await repo_content_service.resolve_commit_sha(
                        "org", "demo", "main", client=client
                    )
                with self.assertRaises(github_service.GitHubNetworkError) as ctx_tree:
                    await repo_content_service.fetch_repository_tree(
                        "org", "demo", sha, client=client
                    )
                with self.assertRaises(github_service.GitHubNetworkError) as ctx_file:
                    await repo_content_service.fetch_file_at_commit(
                        "org", "demo", sha, "README.md", client=client
                    )

        for ctx in (ctx_sha, ctx_tree, ctx_file):
            self.assertNotIn(secret_token, ctx.exception.message)
            self.assertIn("[REDACTED]", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
