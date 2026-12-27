"""Mocked enabled-mode tests for GeminiMentorProvider and POST /api/mentor/explain.

Zero live Gemini or GitHub API calls are made.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend import ai_router, database
from backend.ai_schemas import MentorAnalysis, RepoContextInput
from backend.ai_service import (
    AIMentorError,
    AIMentorFormatError,
    AIMentorRateLimitError,
    AIMentorTimeoutError,
    AIMentorUnavailableError,
    GeminiMentorProvider,
    _extract_interaction_text,
)
from backend.main import app


def _sample_issue() -> dict:
    return {
        "owner": "tiangolo",
        "repo": "fastapi",
        "repository": "tiangolo/fastapi",
        "number": 42,
        "title": "Improve docs example for `Query` validation",
        "state": "open",
        "labels": ["good first issue", "docs"],
        "body": "The example using `Query` should clarify optional parameters.",
        "html_url": "https://github.com/tiangolo/fastapi/issues/42",
        "updated_at": "2026-12-01T10:00:00Z",
    }


def _sample_repo_context() -> RepoContextInput:
    return RepoContextInput(
        description="FastAPI framework",
        default_branch="master",
        languages={"Python": 120000},
        readme_excerpt="FastAPI is a modern web framework for building APIs with Python.",
    )


def _sample_mentor_json() -> dict:
    return {
        "simple_explanation": {
            "summary": "Update a documentation example for query parameter validation.",
            "plain_language": "A contributor needs to clarify how optional query parameters work in the docs.",
        },
        "problem_identification": {
            "what_is_wrong": "The docs example is ambiguous for beginners.",
            "why_it_matters": "Clear examples prevent confusion when learning FastAPI.",
            "expected_outcome": "A clearer explanation of optional Query parameters.",
        },
        "prerequisites_and_skills": {
            "languages": ["Python"],
            "frameworks_and_tools": ["FastAPI", "Markdown"],
            "concepts_to_learn": ["Query parameters"],
        },
        "investigation_steps": [
            {
                "step_number": 1,
                "title": "Read the issue thread",
                "description": "Review the issue description and linked comments.",
                "classification": "suggested",
            }
        ],
        "repository_context": {
            "context_available": True,
            "claims": [
                {
                    "claim": "The repository primarily uses Python.",
                    "classification": "verified",
                    "source": "github_api:languages",
                },
                {
                    "claim": "Unverified quote from README.",
                    "classification": "verified",
                    "source": "github_api:readme",
                },
                {
                    "claim": "Check docs pages covering query parameters.",
                    "classification": "suggested",
                    "source": "ai_reasoning",
                },
            ],
            "limitations": "Full repository source files were not read.",
        },
        "learning_resources": [
            {
                "title": "FastAPI Query Parameters",
                "topic": "Query validation",
                "url": "https://fastapi.tiangolo.com/tutorial/query-params/",
                "is_official": True,
            }
        ],
        "uncertainty_note": "Verify the exact doc file before editing.",
    }


def _model_output_response(payload: dict) -> dict:
    return {
        "steps": [
            {"type": "thought", "content": [{"type": "text", "text": "thinking"}]},
            {
                "type": "model_output",
                "content": [{"type": "text", "text": json.dumps(payload)}],
            },
        ]
    }


class GeminiMentorProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_explain_issue_stateless_request_parsing_and_grounding(self) -> None:
        captured: list[httpx.Request] = []
        fake_key = "fake-gemini-key-secret-value"

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=_model_output_response(_sample_mentor_json()))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = GeminiMentorProvider(
                api_key=fake_key,
                model="gemini-3.6-flash",
                timeout_seconds=10.0,
                api_revision="2026-05-20",
                client=client,
            )
            result = await provider.explain_issue(_sample_issue(), _sample_repo_context())

        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.headers.get("x-goog-api-key"), fake_key)
        self.assertEqual(req.headers.get("Api-Revision"), "2026-05-20")
        body = json.loads(req.content)
        self.assertFalse(body["store"])
        self.assertEqual(body["model"], "gemini-3.6-flash")
        self.assertIsInstance(result, MentorAnalysis)

        claims = result.repository_context.claims
        # Corroborated language claim stays verified
        self.assertEqual(claims[0].classification, "verified")
        # Uncorroborated README claim is downgraded to inferred
        self.assertEqual(claims[1].classification, "inferred")
        # Suggested claim stays suggested
        self.assertEqual(claims[2].classification, "suggested")

    async def test_extract_interaction_text_supports_legacy_and_ignores_invalid(self) -> None:
        self.assertEqual(_extract_interaction_text({"output_text": "hello"}), "hello")
        self.assertEqual(
            _extract_interaction_text(
                {
                    "steps": [
                        {
                            "role": "model",
                            "content": [{"type": "text", "text": "legacy-model"}],
                        }
                    ]
                }
            ),
            "legacy-model",
        )
        self.assertEqual(_extract_interaction_text({"outputs": [{"text": "out"}]}), "out")
        self.assertEqual(_extract_interaction_text(None), "")
        self.assertEqual(_extract_interaction_text({"steps": "bad"}), "")

    async def test_provider_http_errors_and_invalid_responses(self) -> None:
        cases = [
            (429, AIMentorRateLimitError),
            (404, AIMentorUnavailableError),
            (503, AIMentorUnavailableError),
            (401, AIMentorError),
            (403, AIMentorError),
            (500, AIMentorError),
        ]
        for code, expected_exc in cases:
            with self.subTest(status_code=code):
                def handler(_req: httpx.Request, status_code: int = code) -> httpx.Response:
                    return httpx.Response(status_code, json={"error": "boom"})

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    provider = GeminiMentorProvider(
                        api_key="test-key", model="gemini-3.6-flash", client=client
                    )
                    with self.assertRaises(expected_exc):
                        await provider.explain_issue(_sample_issue(), None)

        # Malformed JSON response
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, text="not-json"))
        ) as client:
            provider = GeminiMentorProvider(
                api_key="test-key", model="gemini-3.6-flash", client=client
            )
            with self.assertRaises(AIMentorFormatError):
                await provider.explain_issue(_sample_issue(), None)

    async def test_timeout_and_api_key_scrubbing_on_network_error(self) -> None:
        secret_key = "super-secret-gemini-api-key-999"

        def timeout_handler(_req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client:
            provider = GeminiMentorProvider(
                api_key=secret_key, model="gemini-3.6-flash", client=client
            )
            with self.assertRaises(AIMentorTimeoutError):
                await provider.explain_issue(_sample_issue(), None)

        def net_err_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"failed with key={secret_key}", request=req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(net_err_handler)) as client:
            provider = GeminiMentorProvider(
                api_key=secret_key, model="gemini-3.6-flash", client=client
            )
            with self.assertRaises(AIMentorError) as ctx:
                await provider.explain_issue(_sample_issue(), None)
        self.assertNotIn(secret_key, ctx.exception.message)
        self.assertIn("[REDACTED]", ctx.exception.message)


class MentorExplainRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        database.reset_engine("sqlite+pysqlite:///:memory:", app_env="test")
        database.init_db()
        ai_router._response_cache.clear()
        ai_router._rate_limiter = ai_router.PerUserRateLimiter(per_minute=2, per_hour=5)
        self.client = TestClient(app)

    def _register(self, email: str) -> None:
        res = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Mentor Tester",
                "email": email,
                "password": "StrongPassword1",
                "confirm_password": "StrongPassword1",
                "terms_accepted": True,
            },
        )
        self.assertEqual(res.status_code, 201)

    def test_explain_endpoint_cache_hit_and_rate_limit(self) -> None:
        self._register("mentor_enabled@example.com")
        analysis = MentorAnalysis.model_validate(_sample_mentor_json())

        fake_provider = unittest.mock.MagicMock()
        fake_provider.name = "gemini"
        fake_provider.model = "gemini-3.6-flash"
        fake_provider.explain_issue = AsyncMock(return_value=analysis)

        issue = _sample_issue()
        issue_second = {**issue, "number": 43, "title": "Second issue"}
        issue_third = {**issue, "number": 44, "title": "Third issue"}

        with patch.object(ai_router, "get_mentor_provider", return_value=fake_provider), patch.object(
            ai_router, "fetch_issue_by_number", new=AsyncMock(side_effect=[issue, issue, issue_second, issue_third])
        ), patch.object(
            ai_router, "_fetch_optional_repo_context", new=AsyncMock(return_value=_sample_repo_context())
        ):
            # 1. Fresh request -> cached=False, provider called once
            r1 = self.client.post(
                "/api/mentor/explain",
                json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 42},
            )
            self.assertEqual(r1.status_code, 200)
            body1 = r1.json()
            self.assertFalse(body1["cached"])
            self.assertEqual(body1["provider"], "gemini")
            self.assertEqual(body1["github_source"]["issue_number"], 42)
            self.assertIn("simple_explanation", body1["mentor_analysis"])

            # 2. Identical request -> cached=True, provider NOT called again
            r2 = self.client.post(
                "/api/mentor/explain",
                json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 42},
            )
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(r2.json()["cached"])
            self.assertEqual(fake_provider.explain_issue.await_count, 1)

            # 3. Second distinct issue consumes slot 2/2 -> 200
            r3 = self.client.post(
                "/api/mentor/explain",
                json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 43},
            )
            self.assertEqual(r3.status_code, 200)

            # 4. Third distinct issue exceeds per_minute=2 -> 429
            r4 = self.client.post(
                "/api/mentor/explain",
                json={"owner": "tiangolo", "repo": "fastapi", "issue_number": 44},
            )
            self.assertEqual(r4.status_code, 429)


if __name__ == "__main__":
    unittest.main()
