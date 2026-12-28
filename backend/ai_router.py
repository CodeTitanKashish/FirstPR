import time
from collections import OrderedDict, deque
from datetime import datetime, timezone
from threading import Lock

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from backend.ai_schemas import (
    GitHubIssueSource,
    MentorExplainRequest,
    MentorExplainResponse,
    MentorStatusResponse,
    RepoContextInput,
)
from backend.ai_service import (
    MAX_README_EXCERPT_CHARS,
    AIMentorError,
    AIMentorRateLimitError,
    AIMentorUnavailableError,
    get_mentor_provider,
)
from backend.auth import UserPublic, get_current_user
from backend.config import (
    AI_MENTOR_CACHE_MAX_ENTRIES,
    AI_MENTOR_CACHE_TTL_SECONDS,
    AI_MENTOR_ENABLED,
    AI_MENTOR_RATE_LIMIT_PER_HOUR,
    AI_MENTOR_RATE_LIMIT_PER_MIN,
    APP_ENV,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)
from backend.rate_limit_service import SharedDBRateLimiter
from backend.github_service import (
    REQUEST_TIMEOUT,
    GitHubServiceError,
    fetch_repository_languages,
    fetch_repository_metadata,
    fetch_repository_readme,
    get_github_headers,
)
from backend.issue_finder import fetch_issue_by_number

router = APIRouter(prefix="/api/mentor", tags=["AI Issue Mentor"])

ONE_MINUTE_SECONDS = 60.0
ONE_HOUR_SECONDS = 3600.0


# ---------------------------------------------------------------------------
# In-memory per-user sliding-window rate limiter
# Note: single-process memory only (resets on restart, not shared across workers).
# Replace with a shared store (e.g. Redis) before multi-worker production scaling.
# ---------------------------------------------------------------------------


class PerUserRateLimiter:
    """Thread-safe sliding-window rate limiter keyed by authenticated user ID."""

    def __init__(self, per_minute: int, per_hour: int) -> None:
        self._per_minute = max(1, per_minute)
        self._per_hour = max(self._per_minute, per_hour)
        self._events: dict[int, deque[float]] = {}
        self._lock = Lock()

    def check_and_record(self, user_id: int) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._events.setdefault(user_id, deque())
            hour_cutoff = now - ONE_HOUR_SECONDS
            while bucket and bucket[0] <= hour_cutoff:
                bucket.popleft()

            minute_cutoff = now - ONE_MINUTE_SECONDS
            minute_count = sum(1 for ts in bucket if ts > minute_cutoff)

            if minute_count >= self._per_minute:
                raise AIMentorRateLimitError(
                    f"Rate limit exceeded ({self._per_minute} requests per minute). Please wait a moment."
                )
            if len(bucket) >= self._per_hour:
                raise AIMentorRateLimitError(
                    f"Rate limit exceeded ({self._per_hour} requests per hour). Please try again later."
                )

            bucket.append(now)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


# ---------------------------------------------------------------------------
# Bounded TTL LRU cache for repeated issue explanations
# ---------------------------------------------------------------------------


class BoundedTTLCache:
    """Thread-safe bounded LRU cache with per-entry expiration."""

    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self._ttl_seconds = max(0, ttl_seconds)
        self._max_entries = max(1, max_entries)
        self._store: OrderedDict[tuple, tuple[float, MentorExplainResponse]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: tuple) -> MentorExplainResponse | None:
        if self._ttl_seconds == 0:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: tuple, value: MentorExplainResponse) -> None:
        if self._ttl_seconds == 0:
            return
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


_rate_limiter: PerUserRateLimiter | SharedDBRateLimiter = (
    SharedDBRateLimiter(
        scope="mentor",
        per_minute=AI_MENTOR_RATE_LIMIT_PER_MIN,
        per_hour=AI_MENTOR_RATE_LIMIT_PER_HOUR,
    )
    if APP_ENV in {"staging", "production"}
    else PerUserRateLimiter(
        per_minute=AI_MENTOR_RATE_LIMIT_PER_MIN,
        per_hour=AI_MENTOR_RATE_LIMIT_PER_HOUR,
    )
)
_response_cache = BoundedTTLCache(
    ttl_seconds=AI_MENTOR_CACHE_TTL_SECONDS,
    max_entries=AI_MENTOR_CACHE_MAX_ENTRIES,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _fetch_optional_repo_context(owner: str, repo: str) -> RepoContextInput | None:
    """Fetch public repo metadata, languages, and README excerpt. Soft-fails on error."""
    try:
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            metadata = await fetch_repository_metadata(client, owner, repo)
            languages = await fetch_repository_languages(client, owner, repo)
            readme = await fetch_repository_readme(client, owner, repo)
    except GitHubServiceError:
        return None

    readme_excerpt = readme[:MAX_README_EXCERPT_CHARS] if isinstance(readme, str) else None
    return RepoContextInput(
        description=metadata.get("description"),
        default_branch=metadata.get("default_branch"),
        languages=languages if isinstance(languages, dict) else {},
        readme_excerpt=readme_excerpt,
    )


@router.get("/status", response_model=MentorStatusResponse)
def mentor_status() -> MentorStatusResponse:
    """Report whether the AI Issue Mentor is configured (never exposes secrets)."""
    configured = bool(AI_MENTOR_ENABLED and GEMINI_API_KEY and GEMINI_MODEL)
    return MentorStatusResponse(
        configured=configured,
        provider="gemini" if configured else None,
        model=GEMINI_MODEL if configured else None,
        require_auth=True,
    )


@router.post("/explain", response_model=MentorExplainResponse)
async def explain_issue(
    payload: MentorExplainRequest,
    # Authentication is mandatory and cannot be disabled by environment variables.
    current_user: UserPublic = Depends(get_current_user),
) -> MentorExplainResponse:
    """Explain an authoritative public GitHub issue using the configured AI Mentor."""
    try:
        provider = get_mentor_provider()
    except AIMentorUnavailableError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 1. Fetch authoritative issue data directly from GitHub (rejects pull requests).
    try:
        issue = await fetch_issue_by_number(
            owner=payload.owner,
            repo=payload.repo,
            issue_number=payload.issue_number,
        )
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 2. Check bounded TTL cache before consuming user rate limit or AI quota.
    cache_key = (
        payload.owner.lower(),
        payload.repo.lower(),
        payload.issue_number,
        issue.get("updated_at", ""),
        provider.name,
        provider.model,
        payload.include_repo_context,
    )
    cached_response = _response_cache.get(cache_key)
    if cached_response is not None:
        return cached_response.model_copy(update={"cached": True})

    # 3. Enforce per-user sliding-window rate limit before calling the AI provider.
    try:
        _rate_limiter.check_and_record(current_user.id)
    except AIMentorRateLimitError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 4. Fetch optional public repository context (soft-fails cleanly if unavailable).
    repo_context = (
        await _fetch_optional_repo_context(payload.owner, payload.repo)
        if payload.include_repo_context
        else None
    )

    # 5. Call the configured AI provider (zero personal user info sent).
    try:
        analysis = await provider.explain_issue(issue, repo_context)
    except AIMentorError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 6. Return authoritative GitHub facts separately from AI-generated analysis.
    now_iso = _utc_now_iso()
    github_source = GitHubIssueSource(
        owner=issue["owner"],
        repo=issue["repo"],
        repository=issue["repository"],
        issue_number=issue["number"],
        title=issue["title"],
        state=issue["state"],
        labels=issue["labels"],
        html_url=issue["html_url"],
        updated_at=issue["updated_at"],
        fetched_at=now_iso,
    )

    response = MentorExplainResponse(
        github_source=github_source,
        mentor_analysis=analysis,
        provider=provider.name,
        model=provider.model,
        generated_at=now_iso,
        cached=False,
    )
    _response_cache.set(cache_key, response)
    return response
