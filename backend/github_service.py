from urllib.parse import quote

import base64
import copy
import logging
import time
from collections import OrderedDict
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from urllib.parse import quote, urlparse

import httpx

logger = logging.getLogger(__name__)

# Public GitHub REST API base URL (no personal access token required).
GITHUB_API_BASE = "https://api.github.com"

# Maximum time (in seconds) to wait for a response from GitHub.
REQUEST_TIMEOUT = 10.0

# Short-lived in-memory cache settings (respects GitHub's 60 req/hr unauthenticated limit).
METADATA_CACHE_TTL_SECONDS = 180
LANGUAGES_CACHE_TTL_SECONDS = 300
README_CACHE_TTL_SECONDS = 300
ISSUE_CACHE_TTL_SECONDS = 120

METADATA_CACHE_MAX_ENTRIES = 100
LANGUAGES_CACHE_MAX_ENTRIES = 100
README_CACHE_MAX_ENTRIES = 100
ISSUE_CACHE_MAX_ENTRIES = 200

# Recommended headers for the public GitHub REST API.
DEFAULT_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "FirstPR-APEX_HAYES/0.1.0",
    "X-GitHub-Api-Version": "2022-11-28",
}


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


def clear_github_caches() -> None:
    """Clear all short-lived GitHub API caches (metadata, languages, README, issues)."""
    metadata_cache.clear()
    languages_cache.clear()
    readme_cache.clear()
    issue_cache.clear()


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
    return {
        "limit": _parse_int_header(response.headers, "X-RateLimit-Limit"),
        "remaining": _parse_int_header(response.headers, "X-RateLimit-Remaining"),
        "reset_at": _parse_int_header(response.headers, "X-RateLimit-Reset"),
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
        raise GitHubRateLimitError(
            "GitHub API rate limit exceeded for unauthenticated requests."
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
    """Fetch core repository metadata from GitHub with short-lived caching."""
    cache_key = (owner.strip().lower(), repo.strip().lower())
    hit, cached = metadata_cache.get(cache_key)
    if hit:
        return cached

    url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    try:
        response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise GitHubNetworkError(
            "Request to GitHub timed out while fetching repository metadata.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        raise GitHubNetworkError(
            f"Network error while contacting GitHub: {exc}"
        ) from exc

    _check_response_errors(response, owner, repo)
    data = response.json()
    metadata_cache.set(cache_key, data)
    return data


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

    url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/languages"
    try:
        response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise GitHubNetworkError(
            "Request to GitHub timed out while fetching repository languages.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        raise GitHubNetworkError(
            f"Network error while fetching repository languages: {exc}"
        ) from exc

    _check_response_errors(response, owner, repo)
    data = response.json()
    languages_cache.set(cache_key, data)
    return data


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

    url = f"{GITHUB_API_BASE}/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/readme"
    try:
        response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise GitHubNetworkError(
            "Request to GitHub timed out while fetching README.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        raise GitHubNetworkError(
            f"Network error while fetching README: {exc}"
        ) from exc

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
        headers=DEFAULT_HEADERS,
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
