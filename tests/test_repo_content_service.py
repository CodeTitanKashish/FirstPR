"""Mocked unit tests for backend.repo_content_service (Phase 7 — Stage 1).

No network or AI API calls are made; all GitHub responses are mocked via httpx.MockTransport.
"""

from __future__ import annotations

import base64
import unittest

import httpx

from backend.github_service import (
    GitHubNetworkError,
    GitHubRateLimitError,
    GitHubServiceError,
)
from backend.repo_content_service import (
    MAX_FILE_SIZE_BYTES,
    ContextLimitExceededError,
    FileNotFoundAtRefError,
    FileRenamedError,
    FileTooLargeError,
    InvalidRepositoryPathError,
    SensitiveFileBlockedError,
    UnsupportedFileError,
    clear_caches,
    detect_file_change,
    encode_repo_path,
    fetch_file_at_commit,
    fetch_files_for_context,
    fetch_repository_tree,
    is_sensitive_path,
    resolve_commit_sha,
    validate_repo_path,
)

SHA_A = "a" * 40
BLOB_1 = "1" * 40
BLOB_2 = "2" * 40


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _make_file_payload(path: str, content: bytes, sha: str = BLOB_1, size: int | None = None) -> dict:
    return {
        "type": "file",
        "path": path,
        "name": path.rsplit("/", 1)[-1],
        "sha": sha,
        "size": len(content) if size is None else size,
        "encoding": "base64",
        "content": _b64(content),
        "html_url": f"https://github.com/org/repo/blob/{SHA_A}/{path}",
    }


class RepoContentServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        clear_caches()

    # 1. Commit SHA resolution
    async def test_resolve_commit_sha_and_cache(self) -> None:
        calls = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            assert req.url.host == "api.github.com"
            assert req.url.path == "/repos/org/repo/commits/main"
            return httpx.Response(200, json={"sha": SHA_A.upper()})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            sha1 = await resolve_commit_sha("org", "repo", "main", client=client)
            sha2 = await resolve_commit_sha("org", "repo", "main", client=client)
            # Passing an existing SHA avoids any API call.
            sha3 = await resolve_commit_sha("org", "repo", SHA_A, client=client)

        self.assertEqual(sha1, SHA_A)
        self.assertEqual(sha2, SHA_A)
        self.assertEqual(sha3, SHA_A)
        self.assertEqual(calls["n"], 1)

    async def test_resolve_commit_sha_encodes_slash_in_branch_ref(self) -> None:
        captured = {}

        def handler(req: httpx.Request) -> httpx.Response:
            captured["raw_path"] = req.url.raw_path.decode("ascii")
            return httpx.Response(200, json={"sha": SHA_A})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            sha = await resolve_commit_sha("org", "repo", "feature/fix-bug", client=client)

        self.assertEqual(sha, SHA_A)
        self.assertTrue(captured["raw_path"].endswith("/commits/feature%2Ffix-bug"))

    async def test_resolve_commit_sha_rejects_bad_ref_and_slug(self) -> None:
        def fail_handler(req: httpx.Request) -> httpx.Response:
            raise AssertionError("Should not send request for invalid input")

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
            with self.assertRaises(InvalidRepositoryPathError):
                await resolve_commit_sha("org/evil", "repo", "main", client=client)
            with self.assertRaises(InvalidRepositoryPathError):
                await resolve_commit_sha("org", "repo", "main..other", client=client)

    # 2. Successful repository tree retrieval & classification
    async def test_fetch_repository_tree_classifies_entries_and_caches(self) -> None:
        calls = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            assert req.url.path == f"/repos/org/repo/git/trees/{SHA_A}"
            assert req.url.params.get("recursive") == "1"
            return httpx.Response(
                200,
                json={
                    "sha": SHA_A,
                    "truncated": False,
                    "tree": [
                        {"path": "src", "type": "tree", "mode": "040000", "sha": BLOB_1},
                        {"path": "src/app.py", "type": "blob", "mode": "100644", "size": 512, "sha": BLOB_1},
                        {"path": "src/link.py", "type": "blob", "mode": "120000", "size": 10, "sha": BLOB_1},
                        {"path": "vendor/sub", "type": "commit", "mode": "160000", "sha": BLOB_2},
                        {"path": ".env", "type": "blob", "mode": "100644", "size": 100, "sha": BLOB_1},
                        {"path": "assets/logo.png", "type": "blob", "mode": "100644", "size": 400, "sha": BLOB_1},
                        {"path": "src/big.py", "type": "blob", "mode": "100644", "size": MAX_FILE_SIZE_BYTES + 1, "sha": BLOB_1},
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            tree = await fetch_repository_tree("org", "repo", SHA_A, client=client)
            # Mutate returned object; cached entry must remain untouched.
            tree.entries[0].selectable = True
            tree.entries.clear()
            filtered = await fetch_repository_tree("org", "repo", SHA_A, directory_prefix="src", client=client)
            full_again = await fetch_repository_tree("org", "repo", SHA_A, client=client)

        self.assertFalse(tree.truncated)
        self.assertFalse(tree.cached)
        self.assertTrue(filtered.cached)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(full_again.total_entries, 7)

        by_path = {e.path: e for e in full_again.entries}
        self.assertEqual(by_path["src"].entry_type, "dir")
        self.assertFalse(by_path["src"].selectable)
        self.assertTrue(by_path["src/app.py"].selectable)
        self.assertTrue(by_path["src/link.py"].is_symlink)
        self.assertFalse(by_path["src/link.py"].selectable)
        self.assertTrue(by_path["vendor/sub"].is_submodule)
        self.assertFalse(by_path["vendor/sub"].selectable)
        self.assertTrue(by_path[".env"].is_sensitive)
        self.assertFalse(by_path[".env"].selectable)
        self.assertTrue(by_path["assets/logo.png"].is_binary)
        self.assertFalse(by_path["assets/logo.png"].selectable)
        self.assertTrue(by_path["src/big.py"].is_oversized)
        self.assertFalse(by_path["src/big.py"].selectable)

        self.assertEqual({e.path for e in filtered.entries}, {"src", "src/app.py", "src/link.py", "src/big.py"})

    # 3. Truncated tree handling
    async def test_fetch_repository_tree_preserves_truncated_flag(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "sha": SHA_A,
                    "truncated": True,
                    "tree": [
                        {"path": "README.md", "type": "blob", "mode": "100644", "size": 200, "sha": BLOB_1}
                    ],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            tree = await fetch_repository_tree("org", "repo", SHA_A, client=client)

        self.assertTrue(tree.truncated)
        self.assertEqual(tree.total_entries, 1)

    # 4. Path traversal rejection
    def test_path_traversal_and_arbitrary_url_rejection(self) -> None:
        bad_paths = [
            "",
            "../secret.py",
            "src/../../etc/passwd",
            "/etc/passwd",
            "src/file.py/",
            "src\\file.py",
            "C:/Windows/System32/drivers/etc/hosts",
            "src//app.py",
            "./app.py",
            ".git/config",
            "https://evil.com/steal.py",
            "//evil.com/steal.py",
            "src/app.py?ref=main",
            "src/app.py#L10",
            "src/app\x00.py",
        ]
        for bad in bad_paths:
            with self.subTest(path=bad):
                with self.assertRaises(InvalidRepositoryPathError):
                    validate_repo_path(bad)

        # Safe encoding of legitimate path segments (e.g., spaces)
        self.assertEqual(encode_repo_path("docs/my file.md"), "docs/my%20file.md")

    # 5. Encoded traversal rejection
    def test_encoded_traversal_rejection(self) -> None:
        encoded_bad = [
            "%2e%2e/secret.txt",
            "..%2fsecret.txt",
            "%2E%2E%2Fapp.py",
            "%252e%252e%252fapp.py",
            "src/%252e%252e/app.py",
            "src%5csecret.py",
            "src/file%00.py",
        ]
        for bad in encoded_bad:
            with self.subTest(path=bad):
                with self.assertRaises(InvalidRepositoryPathError):
                    validate_repo_path(bad)

    # 6. Binary and invalid UTF-8 rejection (+ symlink/dir/submodule)
    async def test_binary_invalid_utf8_and_special_types_rejected(self) -> None:
        responses = {
            "src/nulls.txt": _make_file_payload("src/nulls.txt", b"hello\x00world"),
            "src/bad_utf8.txt": _make_file_payload("src/bad_utf8.txt", b"\xff\xfe\x80\x81"),
            "src/link.py": {"type": "symlink", "path": "src/link.py", "sha": BLOB_1, "size": 5},
            "src/sub": {"type": "submodule", "path": "src/sub", "sha": BLOB_1, "size": 0},
            "src/dir": [{"type": "file", "path": "src/dir/a.py"}],
        }

        def handler(req: httpx.Request) -> httpx.Response:
            for path, payload in responses.items():
                if req.url.path.endswith(f"/contents/{path}"):
                    return httpx.Response(200, json=payload)
            return httpx.Response(404, json={"message": "Not Found"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            for path in responses:
                with self.subTest(path=path):
                    with self.assertRaises(UnsupportedFileError):
                        await fetch_file_at_commit("org", "repo", SHA_A, path, client=client)

            # Binary extension is blocked before any HTTP call
            with self.assertRaises(UnsupportedFileError):
                await fetch_file_at_commit("org", "repo", SHA_A, "assets/image.png", client=client)

    # 7. Sensitive filename blocking
    async def test_sensitive_paths_blocked(self) -> None:
        sensitive_paths = [
            ".env",
            ".env.local",
            "config/.env.production",
            "keys/id_rsa",
            "keys/id_ed25519.pub",
            "certs/server.pem",
            "certs/private.key",
            "config/credentials.json",
            "secrets.yaml",
            "gcp/service-account-prod.json",
            ".aws/credentials",
            ".npmrc",
            "data/users.sqlite3",
            "infra/main.tfstate",
            "infra/prod.tfvars",
        ]
        for path in sensitive_paths:
            with self.subTest(path=path):
                self.assertTrue(is_sensitive_path(path))

        # Legitimate source files must remain allowed
        for safe in ["backend/auth.py", "src/utils.ts", "README.md", "docs/getting_started.md"]:
            with self.subTest(safe_path=safe):
                self.assertFalse(is_sensitive_path(safe))

        def fail_handler(req: httpx.Request) -> httpx.Response:
            raise AssertionError("Sensitive file must be blocked before network request")

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
            with self.assertRaises(SensitiveFileBlockedError):
                await fetch_file_at_commit("org", "repo", SHA_A, ".env", client=client)

    # 8. Oversized file & context limit rejection
    async def test_oversized_file_and_context_limits(self) -> None:
        oversized_bytes = b"a" * (MAX_FILE_SIZE_BYTES + 1)
        large_90kb = b"x" * (90 * 1024)

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/big_reported.py"):
                return httpx.Response(200, json={"type": "file", "path": "src/big_reported.py", "sha": BLOB_1, "size": MAX_FILE_SIZE_BYTES + 10, "encoding": "base64", "content": _b64(b"hi")})
            if req.url.path.endswith("/big_decoded.py"):
                return httpx.Response(200, json=_make_file_payload("src/big_decoded.py", oversized_bytes, size=100))
            if req.url.path.endswith("/encoding_none.py"):
                return httpx.Response(200, json={"type": "file", "path": "src/encoding_none.py", "sha": BLOB_1, "size": 2_000_000, "encoding": "none", "content": ""})
            for idx in (1, 2, 3):
                if req.url.path.endswith(f"/f{idx}.py"):
                    return httpx.Response(200, json=_make_file_payload(f"src/f{idx}.py", large_90kb))
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            for p in ("src/big_reported.py", "src/big_decoded.py", "src/encoding_none.py"):
                with self.subTest(path=p):
                    with self.assertRaises(FileTooLargeError):
                        await fetch_file_at_commit("org", "repo", SHA_A, p, client=client)

            # Max 3 files per session
            with self.assertRaises(ContextLimitExceededError):
                await fetch_files_for_context(
                    "org", "repo", SHA_A, ["src/f1.py", "src/f2.py", "src/f3.py", "src/f4.py"], client=client
                )

            # 3 x 90 KB = 270 KB > 250 KB total context limit
            with self.assertRaises(ContextLimitExceededError):
                await fetch_files_for_context(
                    "org", "repo", SHA_A, ["src/f1.py", "src/f2.py", "src/f3.py"], client=client
                )

    # 9. Deleted / missing file handling
    async def test_deleted_or_missing_file_raises_404(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"message": "Not Found"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(FileNotFoundAtRefError) as ctx:
                await fetch_file_at_commit("org", "repo", SHA_A, "src/deleted.py", client=client)

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertIn("src/deleted.py", ctx.exception.message)

    # 10. Renamed file detection
    async def test_renamed_file_detection(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/old_name.py"):
                return httpx.Response(200, json=_make_file_payload("src/new_name.py", b"print('moved')\n", sha=BLOB_2))
            return httpx.Response(200, json=_make_file_payload("src/app.py", b"print('ok')\n", sha=BLOB_1))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(FileRenamedError) as ctx:
                await fetch_file_at_commit("org", "repo", SHA_A, "src/old_name.py", client=client)
            self.assertEqual(ctx.exception.requested_path, "src/old_name.py")
            self.assertEqual(ctx.exception.resolved_path, "src/new_name.py")
            self.assertEqual(ctx.exception.status_code, 409)

            rec = await fetch_file_at_commit("org", "repo", SHA_A, "src/app.py", client=client)
            self.assertEqual(detect_file_change(rec, expected_path="src/old_app.py"), "renamed")
            self.assertEqual(detect_file_change(rec, expected_blob_sha=BLOB_2), "modified")
            self.assertIsNone(detect_file_change(rec, expected_path="src/app.py", expected_blob_sha=BLOB_1))

    # 11. GitHub rate-limit handling (429, 403 exhausted, 403 secondary, 403 forbidden)
    async def test_rate_limit_and_403_handling(self) -> None:
        cases = [
            (httpx.Response(429, json={"message": "Too Many Requests"}), GitHubRateLimitError, 429),
            (
                httpx.Response(403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"}, json={"message": "API rate limit exceeded"}),
                GitHubRateLimitError,
                429,
            ),
            (
                httpx.Response(403, headers={"Retry-After": "60"}, json={"message": "Secondary rate limit"}),
                GitHubRateLimitError,
                429,
            ),
            (httpx.Response(403, json={"message": "Forbidden"}), GitHubServiceError, 403),
        ]
        for idx, (mock_resp, exc_cls, expected_status) in enumerate(cases):
            clear_caches()
            with self.subTest(case=idx):
                def handler(req: httpx.Request, r=mock_resp) -> httpx.Response:
                    return r

                async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                    with self.assertRaises(exc_cls) as ctx:
                        await fetch_file_at_commit("org", "repo", SHA_A, "src/app.py", client=client)
                    self.assertEqual(ctx.exception.status_code, expected_status)

    # 12. Network timeout & request error handling
    async def test_network_timeout_and_connect_error(self) -> None:
        def timeout_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        def connect_handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as client:
            with self.assertRaises(GitHubNetworkError) as ctx:
                await fetch_file_at_commit("org", "repo", SHA_A, "src/app.py", client=client)
            self.assertEqual(ctx.exception.status_code, 504)

        async with httpx.AsyncClient(transport=httpx.MockTransport(connect_handler)) as client:
            with self.assertRaises(GitHubNetworkError) as ctx:
                await fetch_file_at_commit("org", "repo", SHA_A, "src/app.py", client=client)
            self.assertEqual(ctx.exception.status_code, 502)

    # Bonus: valid UTF-8 file fetch + commit-SHA caching + legitimate empty file
    async def test_valid_file_fetch_and_empty_file_and_cache(self) -> None:
        calls = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            if req.url.path.endswith("/empty.py"):
                return httpx.Response(200, json={"type": "file", "path": "src/empty.py", "sha": BLOB_2, "size": 0, "encoding": "base64", "content": "", "html_url": "https://github.com/org/repo/blob/x/src/empty.py"})
            return httpx.Response(200, json=_make_file_payload("src/hello.py", b"print('hi')\nprint('bye')\n"))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            f1 = await fetch_file_at_commit("org", "repo", SHA_A, "src/hello.py", client=client)
            f2 = await fetch_file_at_commit("org", "repo", SHA_A, "src/hello.py", client=client)
            empty = await fetch_file_at_commit("org", "repo", SHA_A, "src/empty.py", client=client)

        self.assertFalse(f1.cached)
        self.assertTrue(f2.cached)
        self.assertEqual(f1.line_count, 2)
        self.assertEqual(f1.blob_sha, BLOB_1)
        self.assertEqual(empty.size_bytes, 0)
        self.assertEqual(empty.content, "")
        self.assertEqual(calls["n"], 2)

    async def test_base64_whitespace_accepted_and_invalid_base64_rejected(self) -> None:
        raw = b"def add(a, b):\n    return a + b\n"
        b64_with_newlines = _b64(raw)[:12] + "\n" + _b64(raw)[12:] + "\n"

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/multiline.py"):
                return httpx.Response(
                    200,
                    json={
                        "type": "file",
                        "path": "src/multiline.py",
                        "sha": BLOB_1,
                        "size": len(raw),
                        "encoding": "base64",
                        "content": b64_with_newlines,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "type": "file",
                    "path": "src/bad_b64.py",
                    "sha": BLOB_2,
                    "size": 10,
                    "encoding": "base64",
                    "content": "not!valid!base64===",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            ok_file = await fetch_file_at_commit("org", "repo", SHA_A, "src/multiline.py", client=client)
            self.assertEqual(ok_file.content, raw.decode("utf-8"))
            with self.assertRaises(UnsupportedFileError):
                await fetch_file_at_commit("org", "repo", SHA_A, "src/bad_b64.py", client=client)


if __name__ == "__main__":
    unittest.main()
