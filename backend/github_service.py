import asyncio
import base64
import copy
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from backend.config import GITHUB_TOKEN

logger = logging.getLogger(__name__)

# Public GitHub REST API base URL (no personal access token required).
GITHUB_API_BASE = "https://api.github.com"

# Maximum time (in seconds) to wait for a response from GitHub.
REQUEST_TIMEOUT = 10.0

# Safe transient retry settings (never retries 403/404/429).
TRANSIENT_RETRY_STATUS_CODES = frozenset({502, 503, 504})
TRANSIENT_MAX_RETRIES = 1
TRANSIENT_RETRY_DELAY_SECONDS = 0.25

# Short-lived in-memory cache settings (respects GitHub's rate limits).
METADATA_CACHE_TTL_SECONDS = 180
LANGUAGES_CACHE_TTL_SECONDS = 300
README_CACHE_TTL_SECONDS = 300
ISSUE_CACHE_TTL_SECONDS = 120
ISSUE_LIST_CACHE_TTL_SECONDS = 120

METADATA_CACHE_MAX_ENTRIES = 100
LANGUAGES_CACHE_MAX_ENTRIES = 100
README_CACHE_MAX_ENTRIES = 100
ISSUE_CACHE_MAX_ENTRIES = 200
ISSUE_LIST_CACHE_MAX_ENTRIES = 100

# Recommended headers for the public GitHub REST API (never contains secrets).
DEFAULT_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "FirstPR-APEX_HAYES/0.1.0",
    "X-GitHub-Api-Version": "2022-11-28",
}


def get_github_headers(*, token: str | None = None) -> dict[str, str]:
    """Return GitHub API request headers, attaching Bearer auth only when configured."""
    headers = dict(DEFAULT_HEADERS)
    resolved_token = (GITHUB_TOKEN if token is None else token).strip()
    if resolved_token:
        headers["Authorization"] = f"Bearer {resolved_token}"
    return headers


def _scrub_github_token(text: str, *, token: str | None = None) -> str:
    """Redact any accidental occurrence of the configured GitHub token."""
    if not text:
        return ""
    resolved_token = (GITHUB_TOKEN if token is None else token).strip()
    if resolved_token and resolved_token in text:
        return text.replace(resolved_token, "[REDACTED]")
    return text


class ShortTTLCache:
    """Thread-safe bounded LRU cache with short per-entry TTL expiration."""

    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self._ttl_seconds = max(0, ttl_seconds)
        self._max_entries = max(1, max_entries)
        self._store: OrderedDict[tuple[Any, ...], tuple[float, Any]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: tuple[Any, ...]) -> tuple[bool, Any]:
        """Return (found, deepcopy(value)) so callers cannot mutate cached entries."""
        if self._ttl_seconds == 0:
            return False, None
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return False, None
            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                return False, None
            self._store.move_to_end(key)
            return True, copy.deepcopy(value)

    def set(self, key: tuple[Any, ...], value: Any) -> None:
        if self._ttl_seconds == 0:
            return
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._store[key] = (expires_at, copy.deepcopy(value))
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


metadata_cache = ShortTTLCache(METADATA_CACHE_TTL_SECONDS, METADATA_CACHE_MAX_ENTRIES)
languages_cache = ShortTTLCache(LANGUAGES_CACHE_TTL_SECONDS, LANGUAGES_CACHE_MAX_ENTRIES)
readme_cache = ShortTTLCache(README_CACHE_TTL_SECONDS, README_CACHE_MAX_ENTRIES)
issue_cache = ShortTTLCache(ISSUE_CACHE_TTL_SECONDS, ISSUE_CACHE_MAX_ENTRIES)
issue_list_cache = ShortTTLCache(ISSUE_LIST_CACHE_TTL_SECONDS, ISSUE_LIST_CACHE_MAX_ENTRIES)

_inflight_lock = Lock()
_inflight_tasks: dict[tuple[Any, ...], asyncio.Task[Any]] = {}


async def _dedupe_async(key: tuple[Any, ...], factory: Callable[[], Awaitable[Any]]) -> Any:
    """Coalesce concurrent identical async GitHub calls into a single upstream request."""
    loop = asyncio.get_running_loop()
    task_key = (id(loop), key)
    owner = False
    with _inflight_lock:
        task = _inflight_tasks.get(task_key)
        if task is None or task.done():
            task = asyncio.create_task(factory())
            _inflight_tasks[task_key] = task
            owner = True
    try:
        result = await asyncio.shield(task)
        return copy.deepcopy(result)
    finally:
        if owner:
            with _inflight_lock:
                if _inflight_tasks.get(task_key) is task:
                    del _inflight_tasks[task_key]


async def _get_with_safe_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout_message: str,
    network_error_prefix: str,
) -> httpx.Response:
    """Execute a GET request with at most one retry for transient 5xx/connect errors.

    Never retries 403, 404, or 429 rate-limit responses. Redacts tokens from error messages.
    """
    attempts = TRANSIENT_MAX_RETRIES + 1
    for attempt in range(attempts):
        try:
            if params is not None:
                response = await client.get(url, params=params)
            else:
                response = await client.get(url)
        except httpx.TimeoutException as exc:
            if attempt + 1 < attempts:
                await asyncio.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
                continue
            raise GitHubNetworkError(timeout_message, status_code=504) from exc
        except httpx.RequestError as exc:
            if attempt + 1 < attempts:
                await asyncio.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
                continue
            safe_err = _scrub_github_token(str(exc))
            raise GitHubNetworkError(f"{network_error_prefix}: {safe_err}") from exc

        if response.status_code in TRANSIENT_RETRY_STATUS_CODES and attempt + 1 < attempts:
            await asyncio.sleep(TRANSIENT_RETRY_DELAY_SECONDS)
            continue
        return response

    raise GitHubNetworkError(timeout_message, status_code=504)


def clear_github_caches() -> None:
    """Clear all short-lived GitHub API caches (metadata, languages, README, issues)."""
    metadata_cache.clear()
    languages_cache.clear()
    readme_cache.clear()
    issue_cache.clear()
    issue_list_cache.clear()
    with _inflight_lock:
        _inflight_tasks.clear()


class GitHubServiceError(Exception):
    """Base error for failures when talking to the GitHub API."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class RepositoryNotFoundError(GitHubServiceError):
    """Raised when the requested GitHub repository does not exist or is private."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=404)


class GitHubRateLimitError(GitHubServiceError):
    """Raised when GitHub's unauthenticated API rate limit is exceeded."""

    def __init__(
        self,
        message: str,
        *,
        limit: int | None = None,
        remaining: int | None = None,
        reset_at: int | None = None,
    ) -> None:
        super().__init__(message, status_code=429)
        self.limit = limit
        self.remaining = remaining
        self.reset_at = reset_at


class GitHubNetworkError(GitHubServiceError):
    """Raised when the server cannot reach GitHub or the request times out."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message, status_code=status_code)


def _parse_int_header(headers: httpx.Headers, name: str) -> int | None:
    raw = headers.get(name)
    if raw is not None and raw.strip().isdigit():
        return int(raw.strip())
    return None


def _extract_rate_limit_info(response: httpx.Response) -> dict[str, int | None]:
    """Read sanitized numeric GitHub rate-limit headers only."""
    reset_at = _parse_int_header(response.headers, "X-RateLimit-Reset")
    if reset_at is None:
        retry_after = _parse_int_header(response.headers, "Retry-After")
        if retry_after is not None:
            reset_at = int(time.time()) + retry_after
    return {
        "limit": _parse_int_header(response.headers, "X-RateLimit-Limit"),
        "remaining": _parse_int_header(response.headers, "X-RateLimit-Remaining"),
        "reset_at": reset_at,
    }


def _safe_endpoint_path(response: httpx.Response) -> str:
    """Return the upstream request path without query parameters."""
    try:
        return urlparse(str(response.url)).path or "<unknown>"
    except Exception:
        return "<unknown>"


def _format_reset_message(reset_at: int | None) -> str:
    if reset_at is None:
        return ""
    try:
        reset_dt = datetime.fromtimestamp(reset_at, tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )
        return f" Rate limit resets at {reset_dt} (Unix timestamp {reset_at})."
    except (OSError, OverflowError, ValueError):
        return f" Rate limit resets at Unix timestamp {reset_at}."


def _check_response_errors(response: httpx.Response, owner: str, repo: str) -> None:
    """Inspect a GitHub HTTP response and raise a clear error when needed."""
    if response.status_code == 404:
        raise RepositoryNotFoundError(
            f"Public repository '{owner}/{repo}' was not found on GitHub."
        )

    rate_info = _extract_rate_limit_info(response)
    if response.status_code == 429 or (
        response.status_code == 403 and rate_info["remaining"] == 0
    ):
        endpoint_path = _safe_endpoint_path(response)
        logger.warning(
            "GitHub API rate limit reached: endpoint=%s status=%s limit=%s remaining=%s reset_at=%s",
            endpoint_path,
            response.status_code,
            rate_info["limit"],
            rate_info["remaining"],
            rate_info["reset_at"],
        )
        reset_hint = _format_reset_message(rate_info["reset_at"])
        mode_hint = (
            "for authenticated requests"
            if GITHUB_TOKEN.strip()
            else "for unauthenticated requests"
        )
        raise GitHubRateLimitError(
            f"GitHub API rate limit exceeded {mode_hint}."
            f"{reset_hint} Please wait and try again later.",
            limit=rate_info["limit"],
            remaining=rate_info["remaining"],
            reset_at=rate_info["reset_at"],
        )

    if response.status_code >= 400:
        raise GitHubServiceError(
            f"GitHub API returned unexpected status {response.status_code} "
            f"for '{owner}/{repo}'.",
            status_code=502,
        )


async def fetch_repository_metadata(
    client: httpx.AsyncClient,
    owner: str,
    repo: str,
) -> dict[str, Any]:
    """Fetch core repository metadata from GitHub with short-lived caching and deduplication."""
    cache_key = (owner.strip().lower(), repo.strip().lower())
    hit, cached = metadata_cache.get(cache_key)
    if hit:
        return cached

    async def _do_fetch() -> dict[str, Any]:
        url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
        response = await _get_with_safe_retry(
            client,
            url,
            timeout_message="Request to GitHub timed out while fetching repository metadata.",
            network_error_prefix="Network error while contacting GitHub",
        )
        _check_response_errors(response, owner, repo)
        data = response.json()
        metadata_cache.set(cache_key, data)
        return data

    return await _dedupe_async(("metadata", cache_key), _do_fetch)


async def fetch_repository_languages(
    client: httpx.AsyncClient,
    owner: str,
    repo: str,
) -> dict[str, int]:
    """Fetch programming languages used in the repository (bytes per language)."""
    cache_key = (owner.strip().lower(), repo.strip().lower())
    hit, cached = languages_cache.get(cache_key)
    if hit:
        return cached

    async def _do_fetch() -> dict[str, int]:
        url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/languages"
        response = await _get_with_safe_retry(
            client,
            url,
            timeout_message="Request to GitHub timed out while fetching repository languages.",
            network_error_prefix="Network error while fetching repository languages",
        )
        _check_response_errors(response, owner, repo)
        data = response.json()
        languages_cache.set(cache_key, data)
        return data

    return await _dedupe_async(("languages", cache_key), _do_fetch)


async def fetch_repository_readme(
    client: httpx.AsyncClient,
    owner: str,
    repo: str,
) -> str | None:
    """Fetch and decode the repository README content, or return None if missing."""
    cache_key = (owner.strip().lower(), repo.strip().lower())
    hit, cached = readme_cache.get(cache_key)
    if hit:
        return cached

    async def _do_fetch() -> str | None:
        url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/readme"
        response = await _get_with_safe_retry(
            client,
            url,
            timeout_message="Request to GitHub timed out while fetching README.",
            network_error_prefix="Network error while fetching README",
        )

        # A repository is still valid even if it does not have a README file.
        if response.status_code == 404:
            readme_cache.set(cache_key, None)
            return None

        _check_response_errors(response, owner, repo)

        payload = response.json()
        encoded_content = payload.get("content")
        encoding = payload.get("encoding")

        if not encoded_content:
            readme_cache.set(cache_key, None)
            return None

        if encoding == "base64":
            decoded_bytes = base64.b64decode(encoded_content)
            decoded = decoded_bytes.decode("utf-8", errors="replace")
            readme_cache.set(cache_key, decoded)
            return decoded

        result = str(encoded_content)
        readme_cache.set(cache_key, result)
        return result

    return await _dedupe_async(("readme", cache_key), _do_fetch)


async def get_repository_details(owner: str, repo: str) -> dict[str, Any]:
    """Collect metadata, languages, and README for a public GitHub repository."""
    clean_owner = owner.strip()
    clean_repo = repo.strip()

    if not clean_owner or not clean_repo:
        raise GitHubServiceError(
            "Both 'owner' and 'repo' must be non-empty.",
            status_code=400,
        )

    # follow_redirects=True ensures renamed repositories (like tiangolo/fastapi
    # -> fastapi/fastapi) still resolve automatically.
    async with httpx.AsyncClient(
        headers=get_github_headers(),
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        metadata = await fetch_repository_metadata(client, clean_owner, clean_repo)
        languages = await fetch_repository_languages(client, clean_owner, clean_repo)
        readme = await fetch_repository_readme(client, clean_owner, clean_repo)

    owner_info = metadata.get("owner") or {}

    return {
        "name": metadata.get("name", clean_repo),
        "owner": owner_info.get("login", clean_owner),
        "description": metadata.get("description"),
        "html_url": metadata.get("html_url", ""),
        "stars": metadata.get("stargazers_count", 0),
        "forks": metadata.get("forks_count", 0),
        "open_issues_count": metadata.get("open_issues_count", 0),
        "default_branch": metadata.get("default_branch", ""),
        "languages": languages,
        "readme": readme,
    }
