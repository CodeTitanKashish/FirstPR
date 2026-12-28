from typing import Any
from urllib.parse import quote

import httpx

from backend.github_service import (
    GITHUB_API_BASE,
    REQUEST_TIMEOUT,
    GitHubServiceError,
    _check_response_errors,
    _dedupe_async,
    _get_with_safe_retry,
    get_github_headers,
    issue_cache,
    issue_list_cache,
)

# Label commonly used across open-source GitHub repositories for newcomers.
BEGINNER_FRIENDLY_LABEL = "good first issue"

# Sensible limit for how many issues a single API call should return.
DEFAULT_PER_PAGE = 10
MAX_PER_PAGE = 50


def _build_label_filter(label: str | None, beginner_friendly: bool) -> list[str]:
    """Combine optional custom label and beginner-friendly filter without duplicates."""
    labels: list[str] = []

    if label:
        for item in label.split(","):
            cleaned = item.strip()
            if cleaned and cleaned.lower() not in {existing.lower() for existing in labels}:
                labels.append(cleaned)

    if beginner_friendly and BEGINNER_FRIENDLY_LABEL not in {
        existing.lower() for existing in labels
    }:
        labels.append(BEGINNER_FRIENDLY_LABEL)

    return labels


def _format_issue(raw_issue: dict[str, Any]) -> dict[str, Any]:
    """Extract only the beginner-useful fields from a raw GitHub issue payload."""
    raw_labels = raw_issue.get("labels") or []
    label_names = [
        str(lbl.get("name", ""))
        for lbl in raw_labels
        if isinstance(lbl, dict) and lbl.get("name")
    ]

    return {
        "number": raw_issue.get("number", 0),
        "title": raw_issue.get("title", ""),
        "body": raw_issue.get("body"),
        "labels": label_names,
        "html_url": raw_issue.get("html_url", ""),
        "created_at": raw_issue.get("created_at", ""),
        "updated_at": raw_issue.get("updated_at", ""),
        "comments": raw_issue.get("comments", 0),
    }


async def find_repository_issues(
    owner: str,
    repo: str,
    label: str | None = None,
    per_page: int = DEFAULT_PER_PAGE,
    beginner_friendly: bool = False,
) -> dict[str, Any]:
    """Fetch open issues (excluding pull requests) from a public GitHub repository."""
    clean_owner = owner.strip()
    clean_repo = repo.strip()

    if not clean_owner or not clean_repo:
        raise GitHubServiceError(
            "Both 'owner' and 'repo' must be non-empty.",
            status_code=400,
        )

    if per_page < 1 or per_page > MAX_PER_PAGE:
        raise GitHubServiceError(
            f"'per_page' must be between 1 and {MAX_PER_PAGE}.",
            status_code=400,
        )

    applied_labels = _build_label_filter(label, beginner_friendly)
    list_cache_key = (
        clean_owner.lower(),
        clean_repo.lower(),
        tuple(sorted(lbl.lower() for lbl in applied_labels)),
        per_page,
    )
    hit, cached = issue_list_cache.get(list_cache_key)
    if hit:
        return cached

    async def _do_fetch_list() -> dict[str, Any]:
        # GitHub's /issues endpoint also returns pull requests. Fetching a slightly
        # larger batch (up to GitHub's max of 100) lets us filter out PRs while
        # still returning up to `per_page` real issues.
        params: dict[str, Any] = {
            "state": "open",
            "per_page": min(100, per_page * 2),
            "sort": "updated",
            "direction": "desc",
        }
        if applied_labels:
            params["labels"] = ",".join(applied_labels)

        url = f"{GITHUB_API_BASE}/repos/{quote(clean_owner, safe='')}/{quote(clean_repo, safe='')}/issues"

        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            response = await _get_with_safe_retry(
                client,
                url,
                params=params,
                timeout_message="Request to GitHub timed out while fetching repository issues.",
                network_error_prefix="Network error while fetching repository issues",
            )

        _check_response_errors(response, clean_owner, clean_repo)

        raw_items = response.json()
        if not isinstance(raw_items, list):
            raise GitHubServiceError(
                f"Unexpected response format from GitHub for '{clean_owner}/{clean_repo}' issues."
            )

        # Exclude pull requests (GitHub marks them with a 'pull_request' key).
        issues = [
            _format_issue(item)
            for item in raw_items
            if isinstance(item, dict) and "pull_request" not in item
        ][:per_page]

        result = {
            "repository": f"{clean_owner}/{clean_repo}",
            "applied_labels": applied_labels,
            "count": len(issues),
            "issues": issues,
        }
        issue_list_cache.set(list_cache_key, result)
        return result

    return await _dedupe_async(("issue_list", list_cache_key), _do_fetch_list)


async def fetch_issue_by_number(
    owner: str,
    repo: str,
    issue_number: int,
) -> dict[str, Any]:
    """Fetch a single authoritative GitHub issue by number (rejects pull requests)."""
    clean_owner = owner.strip()
    clean_repo = repo.strip()

    if not clean_owner or not clean_repo:
        raise GitHubServiceError(
            "Both 'owner' and 'repo' must be non-empty.",
            status_code=400,
        )

    if "/" in clean_owner or "/" in clean_repo or " " in clean_owner or " " in clean_repo:
        raise GitHubServiceError(
            "Owner and repository names must not contain spaces or slashes.",
            status_code=400,
        )

    if issue_number < 1:
        raise GitHubServiceError(
            "'issue_number' must be a positive integer.",
            status_code=400,
        )

    cache_key = (clean_owner.lower(), clean_repo.lower(), issue_number)
    hit, cached = issue_cache.get(cache_key)
    if hit:
        return cached

    async def _do_fetch_issue() -> dict[str, Any]:
        url = (
            f"{GITHUB_API_BASE}/repos/"
            f"{quote(clean_owner, safe='')}/"
            f"{quote(clean_repo, safe='')}/issues/{issue_number}"
        )

        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            response = await _get_with_safe_retry(
                client,
                url,
                timeout_message="Request to GitHub timed out while fetching the issue.",
                network_error_prefix="Network error while fetching the issue",
            )

        _check_response_errors(response, clean_owner, clean_repo)

        raw_issue = response.json()
        if not isinstance(raw_issue, dict):
            raise GitHubServiceError(
                f"Unexpected response format from GitHub for '{clean_owner}/{clean_repo}#{issue_number}'."
            )

        # GitHub returns pull requests on the /issues/{number} endpoint too.
        if "pull_request" in raw_issue:
            raise GitHubServiceError(
                f"#{issue_number} in '{clean_owner}/{clean_repo}' is a pull request, not an issue.",
                status_code=400,
            )

        formatted = _format_issue(raw_issue)
        formatted["owner"] = clean_owner
        formatted["repo"] = clean_repo
        formatted["repository"] = f"{clean_owner}/{clean_repo}"
        formatted["state"] = str(raw_issue.get("state", "unknown"))
        issue_cache.set(cache_key, formatted)
        return formatted

    return await _dedupe_async(("issue", cache_key), _do_fetch_issue)
