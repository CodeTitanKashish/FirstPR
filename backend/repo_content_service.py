"""Safe, read-only GitHub repository content service (Phase 7 — Stage 1).

Retrieves immutable commit SHAs, recursive repository trees, and exact UTF-8
file snapshots from the public unauthenticated GitHub REST API while strictly
validating paths, blocking sensitive/binary/oversized files, and caching
immutable commit-SHA responses to respect GitHub's 60 req/hr limit.

Note: Never imports or calls any AI provider, never reads local secrets, and
never fetches arbitrary user-supplied URLs.
"""

from __future__ import annotations

import base64
import posixpath
import re
import time
from collections import OrderedDict
from threading import Lock
from typing import Any
from urllib.parse import quote, unquote

import httpx
from pydantic import BaseModel, Field

from backend.github_service import (
    GITHUB_API_BASE,
    REQUEST_TIMEOUT,
    GitHubNetworkError,
    GitHubRateLimitError,
    GitHubServiceError,
    _scrub_github_token,
    get_github_headers,
)

# ---------------------------------------------------------------------------
# Approved Phase 7 limits
# ---------------------------------------------------------------------------
MAX_FILES_PER_SESSION = 3
MAX_FILE_SIZE_BYTES = 100 * 1024  # 100 KB
MAX_TOTAL_CONTEXT_BYTES = 250 * 1024  # 250 KB
MAX_PATH_LENGTH = 500
MAX_SLUG_LENGTH = 100
MAX_REF_LENGTH = 200
MAX_BINARY_CONTROL_RATIO = 0.05

# Cache settings (commit-SHA content is immutable; ref resolution is short-lived)
REF_CACHE_TTL_SECONDS = 300
IMMUTABLE_CACHE_TTL_SECONDS = 3600
REF_CACHE_MAX_ENTRIES = 100
TREE_CACHE_MAX_ENTRIES = 50
FILE_CACHE_MAX_ENTRIES = 200

_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_ENCODED_TRAVERSAL_RE = re.compile(r"%(?:2e|2f|5c|00)", re.IGNORECASE)
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")

# Sensitive directory segments and filenames that must never be fetched or sent to AI.
SENSITIVE_DIR_SEGMENTS = frozenset(
    {".git", ".ssh", ".gnupg", ".aws", ".kube", ".docker"}
)

SENSITIVE_BASENAMES = frozenset(
    {
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".dockercfg",
        ".htpasswd",
        ".pgpass",
        "authorized_keys",
        "known_hosts",
        "aws_credentials",
        "credentials",
        "credentials.json",
        "credentials.yaml",
        "credentials.yml",
        "credentials.toml",
        "credentials.ini",
        "credentials.xml",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.toml",
        "secrets.ini",
        "secrets.env",
        ".secrets",
        "wp-config.php",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
    }
)

SENSITIVE_BASENAME_PREFIXES = (
    "id_rsa.",
    "id_dsa.",
    "id_ecdsa.",
    "id_ed25519.",
    "service-account",
    "serviceaccount",
    "google-credentials",
    "client_secret",
)

SENSITIVE_EXTENSIONS = frozenset(
    {
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
        ".der",
        ".crt",
        ".cer",
        ".ppk",
        ".gpg",
        ".asc",
        ".kdbx",
        ".tfstate",
        ".tfvars",
        ".sqlite",
        ".sqlite3",
        ".db",
    }
)

# Known binary / non-text extensions rejected before fetching content.
BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".tif",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".dat",
        ".class",
        ".pyc",
        ".pyo",
        ".o",
        ".a",
        ".obj",
        ".wasm",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".mov",
        ".avi",
        ".wav",
        ".flac",
        ".ogg",
        ".webm",
        ".parquet",
        ".pickle",
        ".pkl",
        ".npy",
        ".npz",
        ".h5",
        ".hdf5",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
    }
)


# ---------------------------------------------------------------------------
# Error hierarchy (extends existing GitHubServiceError)
# ---------------------------------------------------------------------------


class InvalidRepositoryPathError(GitHubServiceError):
    """Raised when a repository slug, git ref, or file path fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400)


class SensitiveFileBlockedError(GitHubServiceError):
    """Raised when attempting to access a blocked sensitive/credential path."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=403)


class UnsupportedFileError(GitHubServiceError):
    """Raised for binary, non-UTF-8, null-byte, symlink, submodule, or dir entries."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=415)


class FileTooLargeError(GitHubServiceError):
    """Raised when a requested file exceeds MAX_FILE_SIZE_BYTES."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=413)


class ContextLimitExceededError(GitHubServiceError):
    """Raised when selected files exceed count or total byte limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=413)


class FileNotFoundAtRefError(GitHubServiceError):
    """Raised when a file does not exist at the requested commit SHA (deleted/missing)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=404)


class FileRenamedError(GitHubServiceError):
    """Raised when GitHub resolves a requested path to a different canonical path."""

    def __init__(
        self,
        requested_path: str,
        resolved_path: str,
        blob_sha: str | None = None,
    ) -> None:
        super().__init__(
            f"Requested path '{requested_path}' resolved to a different path "
            f"'{resolved_path}' on GitHub. Please re-select the canonical path.",
            status_code=409,
        )
        self.requested_path = requested_path
        self.resolved_path = resolved_path
        self.blob_sha = blob_sha


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class RepoTreeEntry(BaseModel):
    """Single entry returned from a repository tree listing."""

    path: str
    name: str
    entry_type: str  # "file" | "dir" | "symlink" | "submodule"
    size_bytes: int | None = None
    blob_sha: str | None = None
    selectable: bool = False
    is_sensitive: bool = False
    is_binary: bool = False
    is_oversized: bool = False
    is_symlink: bool = False
    is_submodule: bool = False
    unavailable_reason: str | None = None


class RepoTreeResult(BaseModel):
    """Repository tree snapshot pinned to an immutable commit SHA."""

    owner: str
    repo: str
    repository: str
    commit_sha: str
    truncated: bool = False
    entries: list[RepoTreeEntry] = Field(default_factory=list)
    total_entries: int = 0
    cached: bool = False


class RepoFileContent(BaseModel):
    """Authoritative UTF-8 text file snapshot pinned to an immutable commit SHA."""

    owner: str
    repo: str
    repository: str
    commit_sha: str
    path: str
    name: str
    blob_sha: str
    size_bytes: int
    html_url: str
    encoding: str = "utf-8"
    line_count: int
    content: str
    cached: bool = False


class RepoContextBundle(BaseModel):
    """Validated batch of files loaded at the same immutable commit SHA."""

    owner: str
    repo: str
    repository: str
    commit_sha: str
    files: list[RepoFileContent]
    total_bytes: int


# ---------------------------------------------------------------------------
# Thread-safe bounded TTL LRU cache (local to this service)
# ---------------------------------------------------------------------------


class _BoundedTTLCache:
    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self._ttl_seconds = max(0, ttl_seconds)
        self._max_entries = max(1, max_entries)
        self._store: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: tuple) -> Any | None:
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

    def set(self, key: tuple, value: Any) -> None:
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


_ref_cache = _BoundedTTLCache(REF_CACHE_TTL_SECONDS, REF_CACHE_MAX_ENTRIES)
_tree_cache = _BoundedTTLCache(IMMUTABLE_CACHE_TTL_SECONDS, TREE_CACHE_MAX_ENTRIES)
_file_cache = _BoundedTTLCache(IMMUTABLE_CACHE_TTL_SECONDS, FILE_CACHE_MAX_ENTRIES)


def clear_caches() -> None:
    """Clear all in-memory ref, tree, and file caches."""
    _ref_cache.clear()
    _tree_cache.clear()
    _file_cache.clear()


# ---------------------------------------------------------------------------
# Strict validation & classification helpers
# ---------------------------------------------------------------------------


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_repo_slug(owner: str, repo: str) -> tuple[str, str]:
    """Validate GitHub owner and repository identifiers strictly."""
    if not isinstance(owner, str) or not isinstance(repo, str):
        raise InvalidRepositoryPathError("Owner and repository names must be strings.")

    clean_owner = owner.strip()
    clean_repo = repo.strip()

    for label, value in (("owner", clean_owner), ("repo", clean_repo)):
        if not value or len(value) > MAX_SLUG_LENGTH:
            raise InvalidRepositoryPathError(
                f"'{label}' must be between 1 and {MAX_SLUG_LENGTH} characters."
            )
        if _has_control_chars(value) or any(ch.isspace() for ch in value):
            raise InvalidRepositoryPathError(
                f"'{label}' must not contain whitespace or control characters."
            )
        if any(tok in value for tok in ("/", "\\", "?", "#", "%")):
            raise InvalidRepositoryPathError(
                f"'{label}' contains disallowed characters."
            )
        if value in (".", "..") or ".." in value:
            raise InvalidRepositoryPathError(
                f"'{label}' must not contain path traversal sequences."
            )

    return clean_owner, clean_repo


def validate_git_ref(ref: str) -> str:
    """Validate a git branch, tag, or commit SHA reference."""
    if not isinstance(ref, str):
        raise InvalidRepositoryPathError("Git reference must be a string.")

    cleaned = ref.strip()
    if not cleaned or len(cleaned) > MAX_REF_LENGTH:
        raise InvalidRepositoryPathError(
            f"Git reference must be between 1 and {MAX_REF_LENGTH} characters."
        )
    if _has_control_chars(cleaned) or any(ch.isspace() for ch in cleaned):
        raise InvalidRepositoryPathError(
            "Git reference must not contain whitespace or control characters."
        )
    if any(tok in cleaned for tok in ("\\", "?", "#", "%", "..", "//", "@{")):
        raise InvalidRepositoryPathError("Git reference contains disallowed sequences.")
    if cleaned.startswith(("/", "-")) or cleaned.endswith(("/", ".")):
        raise InvalidRepositoryPathError("Git reference has invalid leading or trailing characters.")

    return cleaned


def validate_commit_sha(commit_sha: str) -> str:
    """Require an exact 40-character lowercase hexadecimal git commit SHA."""
    if not isinstance(commit_sha, str):
        raise InvalidRepositoryPathError("Commit SHA must be a string.")

    cleaned = commit_sha.strip().lower()
    if not _COMMIT_SHA_RE.match(cleaned):
        raise InvalidRepositoryPathError(
            "Expected a valid 40-character hexadecimal git commit SHA."
        )
    return cleaned


def validate_repo_path(raw_path: str) -> str:
    """Validate and normalize a repository-relative path.

    Rejects arbitrary URLs, absolute paths, backslashes, Windows drive letters,
    query/fragment characters, null bytes, control chars, traversal segments,
    and single/double URL-encoded traversal attempts.
    """
    if not isinstance(raw_path, str):
        raise InvalidRepositoryPathError("Repository path must be a string.")

    if not raw_path or len(raw_path) > MAX_PATH_LENGTH:
        raise InvalidRepositoryPathError(
            f"Repository path must be between 1 and {MAX_PATH_LENGTH} characters."
        )

    # Reject raw null bytes, control characters, URL schemes, and query/fragment markers.
    if "\x00" in raw_path or _has_control_chars(raw_path):
        raise InvalidRepositoryPathError("Repository path contains disallowed control characters.")
    if "://" in raw_path or raw_path.startswith("//"):
        raise InvalidRepositoryPathError("Arbitrary URLs are not allowed as repository paths.")
    if "?" in raw_path or "#" in raw_path:
        raise InvalidRepositoryPathError("Repository path must not contain query or fragment markers.")

    # Reject single-encoded traversal/separator tokens immediately.
    if _ENCODED_TRAVERSAL_RE.search(raw_path):
        raise InvalidRepositoryPathError("Encoded path traversal or separator sequences are not allowed.")

    # Iteratively URL-decode to catch double/multi-encoded traversal attempts.
    decoded = raw_path
    for _ in range(4):
        next_decoded = unquote(decoded)
        if "\x00" in next_decoded or _has_control_chars(next_decoded):
            raise InvalidRepositoryPathError("Encoded control characters are not allowed in repository paths.")
        if "://" in next_decoded or next_decoded.startswith("//"):
            raise InvalidRepositoryPathError("Encoded URLs are not allowed as repository paths.")
        if "\\" in next_decoded or next_decoded.startswith("/"):
            raise InvalidRepositoryPathError("Absolute paths or backslashes are not allowed.")
        if _WINDOWS_DRIVE_RE.match(next_decoded):
            raise InvalidRepositoryPathError("Drive-qualified paths are not allowed.")
        if any(seg in (".", "..") for seg in next_decoded.split("/")):
            raise InvalidRepositoryPathError("Path traversal segments ('.' or '..') are not allowed.")
        if next_decoded == decoded:
            break
        decoded = next_decoded

    if raw_path.startswith("/") or raw_path.endswith("/") or "\\" in raw_path:
        raise InvalidRepositoryPathError(
            "Repository path must be relative, use forward slashes, and not start or end with '/'."
        )
    if _WINDOWS_DRIVE_RE.match(raw_path):
        raise InvalidRepositoryPathError("Drive-qualified paths are not allowed.")

    segments = raw_path.split("/")
    for seg in segments:
        if not seg or seg in (".", ".."):
            raise InvalidRepositoryPathError(
                "Repository path contains empty or traversal segments."
            )
        if seg.lower() == ".git":
            raise InvalidRepositoryPathError("Access to '.git' internals is not allowed.")

    return "/".join(segments)


def encode_repo_path(path: str) -> str:
    """Validate a repo-relative path and URL-encode each path segment individually."""
    normalized = validate_repo_path(path)
    return "/".join(quote(segment, safe="") for segment in normalized.split("/"))


def is_sensitive_path(path: str) -> bool:
    """Return True if the normalized path matches blocked secret/credential patterns."""
    segments = [seg.lower() for seg in path.split("/")]
    if any(seg in SENSITIVE_DIR_SEGMENTS for seg in segments):
        return True

    basename = segments[-1]
    if basename == ".env" or basename.startswith(".env."):
        return True
    if basename in SENSITIVE_BASENAMES:
        return True
    if basename.startswith(SENSITIVE_BASENAME_PREFIXES):
        return True
    if ".tfstate." in basename:
        return True

    _, ext = posixpath.splitext(basename)
    if ext in SENSITIVE_EXTENSIONS:
        return True

    return False


def is_binary_extension(path: str) -> bool:
    """Return True if the file extension is known to be binary/non-text."""
    basename = path.rsplit("/", 1)[-1].lower()
    _, ext = posixpath.splitext(basename)
    return ext in BINARY_EXTENSIONS


def _is_probably_binary_bytes(raw_bytes: bytes) -> bool:
    """Detect binary content via null bytes or elevated non-printable control chars."""
    if not raw_bytes:
        return False
    if b"\x00" in raw_bytes:
        return True
    # Allowed whitespace control bytes: tab(9), LF(10), VT(11), FF(12), CR(13)
    control_count = sum(1 for b in raw_bytes if (b < 32 and b not in (9, 10, 11, 12, 13)) or b == 127)
    return (control_count / len(raw_bytes)) > MAX_BINARY_CONTROL_RATIO


def _check_scoped_response_errors(
    response: httpx.Response,
    *,
    not_found_message: str,
    context_label: str,
) -> None:
    """Check GitHub HTTP response status and raise specific, safe errors."""
    status = response.status_code

    if status == 404:
        raise FileNotFoundAtRefError(not_found_message)

    rate_remaining = response.headers.get("X-RateLimit-Remaining")
    retry_after = response.headers.get("Retry-After")

    if status == 429 or (status == 403 and rate_remaining == "0"):
        reset_hint = ""
        reset_ts = response.headers.get("X-RateLimit-Reset")
        if reset_ts and reset_ts.isdigit():
            reset_hint = f" Rate limit resets at Unix timestamp {reset_ts}."
        raise GitHubRateLimitError(
            "GitHub API rate limit exceeded for unauthenticated requests (60/hour)."
            f"{reset_hint} Please wait and try again later."
        )

    if status == 403:
        msg = ""
        try:
            payload = response.json()
            if isinstance(payload, dict):
                msg = str(payload.get("message", ""))
        except ValueError:
            msg = ""
        if retry_after or "rate limit" in msg.lower():
            raise GitHubRateLimitError(
                "GitHub API secondary rate limit reached. Please wait and try again later."
            )
        raise GitHubServiceError(
            f"GitHub API denied access (403) while {context_label}.",
            status_code=403,
        )

    if status >= 400:
        raise GitHubServiceError(
            f"GitHub API returned unexpected status {status} while {context_label}.",
            status_code=502,
        )


def _safe_json(response: httpx.Response, context_label: str) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise GitHubServiceError(
            f"GitHub API returned invalid JSON while {context_label}.",
            status_code=502,
        ) from exc


def _classify_tree_entry(raw_entry: dict[str, Any]) -> RepoTreeEntry | None:
    """Convert a raw GitHub git/trees entry into a safe RepoTreeEntry."""
    raw_path = raw_entry.get("path")
    if not isinstance(raw_path, str):
        return None
    try:
        path = validate_repo_path(raw_path)
    except InvalidRepositoryPathError:
        # Skip invalid or .git-internal paths defensively rather than exposing them.
        return None

    name = path.rsplit("/", 1)[-1]
    raw_type = str(raw_entry.get("type", ""))
    mode = str(raw_entry.get("mode", ""))
    raw_size = raw_entry.get("size")
    size_bytes = raw_size if isinstance(raw_size, int) and raw_size >= 0 else None
    blob_sha = str(raw_entry["sha"]) if isinstance(raw_entry.get("sha"), str) else None

    if raw_type == "tree":
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="dir",
            blob_sha=blob_sha,
            selectable=False,
        )

    if raw_type == "commit" or mode == "160000":
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="submodule",
            blob_sha=blob_sha,
            is_submodule=True,
            selectable=False,
            unavailable_reason="Submodules are not supported.",
        )

    if mode == "120000":
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="symlink",
            size_bytes=size_bytes,
            blob_sha=blob_sha,
            is_symlink=True,
            selectable=False,
            unavailable_reason="Symlink files are not supported.",
        )

    if is_sensitive_path(path):
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="file",
            size_bytes=size_bytes,
            blob_sha=blob_sha,
            is_sensitive=True,
            selectable=False,
            unavailable_reason="Sensitive or credential file is blocked.",
        )

    if is_binary_extension(path):
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="file",
            size_bytes=size_bytes,
            blob_sha=blob_sha,
            is_binary=True,
            selectable=False,
            unavailable_reason="Binary or unsupported file type.",
        )

    if size_bytes is not None and size_bytes > MAX_FILE_SIZE_BYTES:
        return RepoTreeEntry(
            path=path,
            name=name,
            entry_type="file",
            size_bytes=size_bytes,
            blob_sha=blob_sha,
            is_oversized=True,
            selectable=False,
            unavailable_reason=f"File exceeds {MAX_FILE_SIZE_BYTES // 1024} KB limit.",
        )

    return RepoTreeEntry(
        path=path,
        name=name,
        entry_type="file",
        size_bytes=size_bytes,
        blob_sha=blob_sha,
        selectable=True,
    )


def detect_file_change(
    file_record: RepoFileContent,
    *,
    expected_path: str | None = None,
    expected_blob_sha: str | None = None,
) -> str | None:
    """Detect rename or content drift relative to a previously inspected snapshot.

    Returns a short reason string ('renamed' or 'modified') or None if unchanged.
    """
    if expected_path is not None:
        normalized_expected = validate_repo_path(expected_path)
        if file_record.path != normalized_expected:
            return "renamed"
    if expected_blob_sha is not None and file_record.blob_sha != expected_blob_sha.strip().lower():
        return "modified"
    return None


# ---------------------------------------------------------------------------
# Public async GitHub API helpers (read-only, unauthenticated, commit-pinned)
# ---------------------------------------------------------------------------


async def resolve_commit_sha(
    owner: str,
    repo: str,
    ref: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> str:
    """Resolve a branch, tag, or commit reference to an immutable 40-char commit SHA."""
    clean_owner, clean_repo = validate_repo_slug(owner, repo)
    clean_ref = validate_git_ref(ref)

    # Already an immutable commit SHA — return normalized lowercase SHA without an API call.
    if _COMMIT_SHA_RE.match(clean_ref.lower()):
        return clean_ref.lower()

    cache_key = (clean_owner.lower(), clean_repo.lower(), clean_ref)
    cached_sha = _ref_cache.get(cache_key)
    if isinstance(cached_sha, str):
        return cached_sha

    url = (
        f"{GITHUB_API_BASE}/repos/"
        f"{quote(clean_owner, safe='')}/"
        f"{quote(clean_repo, safe='')}/commits/"
        f"{quote(clean_ref, safe='')}"
    )

    async def _send(active_client: httpx.AsyncClient) -> httpx.Response:
        return await active_client.get(url)

    try:
        if client is not None:
            response = await _send(client)
        else:
            async with httpx.AsyncClient(
                headers=get_github_headers(),
                timeout=REQUEST_TIMEOUT,
                follow_redirects=True,
            ) as local_client:
                response = await _send(local_client)
    except httpx.TimeoutException as exc:
        raise GitHubNetworkError(
            "Request to GitHub timed out while resolving commit SHA.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        raise GitHubNetworkError(
            f"Network error while resolving commit SHA: {_scrub_github_token(str(exc))}"
        ) from exc

    _check_scoped_response_errors(
        response,
        not_found_message=f"Reference '{clean_ref}' was not found in '{clean_owner}/{clean_repo}'.",
        context_label=f"resolving ref '{clean_ref}'",
    )

    payload = _safe_json(response, f"resolving ref '{clean_ref}'")
    raw_sha = payload.get("sha") if isinstance(payload, dict) else None
    if not isinstance(raw_sha, str):
        raise GitHubServiceError(
            f"GitHub did not return a commit SHA for '{clean_owner}/{clean_repo}@{clean_ref}'.",
            status_code=502,
        )

    commit_sha = validate_commit_sha(raw_sha)
    _ref_cache.set(cache_key, commit_sha)
    return commit_sha


async def fetch_repository_tree(
    owner: str,
    repo: str,
    commit_sha: str,
    *,
    directory_prefix: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> RepoTreeResult:
    """Fetch the recursive repository tree pinned to an immutable commit SHA."""
    clean_owner, clean_repo = validate_repo_slug(owner, repo)
    clean_sha = validate_commit_sha(commit_sha)
    clean_prefix = validate_repo_path(directory_prefix) if directory_prefix else None

    cache_key = (clean_owner.lower(), clean_repo.lower(), clean_sha)
    cached_tree = _tree_cache.get(cache_key)
    if isinstance(cached_tree, RepoTreeResult):
        result = cached_tree.model_copy(deep=True, update={"cached": True})
    else:
        url = (
            f"{GITHUB_API_BASE}/repos/"
            f"{quote(clean_owner, safe='')}/"
            f"{quote(clean_repo, safe='')}/git/trees/{clean_sha}"
        )

        async def _send(active_client: httpx.AsyncClient) -> httpx.Response:
            return await active_client.get(url, params={"recursive": "1"})

        try:
            if client is not None:
                response = await _send(client)
            else:
                async with httpx.AsyncClient(
                    headers=get_github_headers(),
                    timeout=REQUEST_TIMEOUT,
                    follow_redirects=True,
                ) as local_client:
                    response = await _send(local_client)
        except httpx.TimeoutException as exc:
            raise GitHubNetworkError(
                "Request to GitHub timed out while fetching repository tree.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise GitHubNetworkError(
                f"Network error while fetching repository tree: {_scrub_github_token(str(exc))}"
            ) from exc

        _check_scoped_response_errors(
            response,
            not_found_message=f"Tree for commit '{clean_sha}' was not found in '{clean_owner}/{clean_repo}'.",
            context_label=f"fetching repository tree at '{clean_sha[:8]}'",
        )

        payload = _safe_json(response, "fetching repository tree")
        if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
            raise GitHubServiceError(
                f"Unexpected tree response format from GitHub for '{clean_owner}/{clean_repo}'.",
                status_code=502,
            )

        entries: list[RepoTreeEntry] = []
        for raw_entry in payload["tree"]:
            if not isinstance(raw_entry, dict):
                continue
            parsed = _classify_tree_entry(raw_entry)
            if parsed is not None:
                entries.append(parsed)

        result = RepoTreeResult(
            owner=clean_owner,
            repo=clean_repo,
            repository=f"{clean_owner}/{clean_repo}",
            commit_sha=clean_sha,
            truncated=bool(payload.get("truncated", False)),
            entries=entries,
            total_entries=len(entries),
            cached=False,
        )
        _tree_cache.set(cache_key, result.model_copy(deep=True))

    if clean_prefix:
        prefix_slash = f"{clean_prefix}/"
        filtered = [e.model_copy(deep=True) for e in result.entries if e.path == clean_prefix or e.path.startswith(prefix_slash)]
        return result.model_copy(
            deep=True,
            update={"entries": filtered, "total_entries": len(filtered)},
        )

    return result


async def fetch_file_at_commit(
    owner: str,
    repo: str,
    commit_sha: str,
    path: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> RepoFileContent:
    """Fetch a single UTF-8 text file pinned to an immutable commit SHA.

    Strictly rejects traversal paths, sensitive files, binary extensions,
    symlinks, submodules, directories, files over 100 KB, null bytes,
    invalid UTF-8, missing/deleted files, and unexpected renamed paths.
    """
    clean_owner, clean_repo = validate_repo_slug(owner, repo)
    clean_sha = validate_commit_sha(commit_sha)
    normalized_path = validate_repo_path(path)

    if is_sensitive_path(normalized_path):
        raise SensitiveFileBlockedError(
            f"Access to sensitive file '{normalized_path}' is blocked."
        )

    if is_binary_extension(normalized_path):
        raise UnsupportedFileError(
            f"File '{normalized_path}' has a binary or unsupported file extension."
        )

    cache_key = (clean_owner.lower(), clean_repo.lower(), clean_sha, normalized_path)
    cached_file = _file_cache.get(cache_key)
    if isinstance(cached_file, RepoFileContent):
        return cached_file.model_copy(update={"cached": True})

    encoded_path = encode_repo_path(normalized_path)
    url = (
        f"{GITHUB_API_BASE}/repos/"
        f"{quote(clean_owner, safe='')}/"
        f"{quote(clean_repo, safe='')}/contents/{encoded_path}"
    )

    async def _send(active_client: httpx.AsyncClient) -> httpx.Response:
        return await active_client.get(url, params={"ref": clean_sha})

    try:
        if client is not None:
            response = await _send(client)
        else:
            async with httpx.AsyncClient(
                headers=get_github_headers(),
                timeout=REQUEST_TIMEOUT,
                follow_redirects=True,
            ) as local_client:
                response = await _send(local_client)
    except httpx.TimeoutException as exc:
        raise GitHubNetworkError(
            f"Request to GitHub timed out while fetching '{normalized_path}'.",
            status_code=504,
        ) from exc
    except httpx.RequestError as exc:
        raise GitHubNetworkError(
            f"Network error while fetching '{normalized_path}': {_scrub_github_token(str(exc))}"
        ) from exc

    _check_scoped_response_errors(
        response,
        not_found_message=(
            f"File '{normalized_path}' was not found at commit '{clean_sha[:8]}' "
            f"in '{clean_owner}/{clean_repo}' (it may have been deleted or renamed)."
        ),
        context_label=f"fetching file '{normalized_path}'",
    )

    payload = _safe_json(response, f"fetching file '{normalized_path}'")

    if isinstance(payload, list):
        raise UnsupportedFileError(
            f"Path '{normalized_path}' points to a directory, not a file."
        )
    if not isinstance(payload, dict):
        raise GitHubServiceError(
            f"Unexpected content response format from GitHub for '{normalized_path}'.",
            status_code=502,
        )

    entry_type = str(payload.get("type", ""))
    if entry_type == "symlink":
        raise UnsupportedFileError(f"Symlink '{normalized_path}' is not supported.")
    if entry_type == "submodule":
        raise UnsupportedFileError(f"Submodule '{normalized_path}' is not supported.")
    if entry_type == "dir":
        raise UnsupportedFileError(
            f"Path '{normalized_path}' points to a directory, not a file."
        )
    if entry_type != "file":
        raise UnsupportedFileError(
            f"Unsupported GitHub content type '{entry_type}' for '{normalized_path}'."
        )

    # Detect server-side rename or canonical path mismatch (do not silently substitute).
    raw_actual_path = payload.get("path")
    if isinstance(raw_actual_path, str):
        actual_path = validate_repo_path(raw_actual_path)
        if actual_path != normalized_path:
            raise FileRenamedError(
                requested_path=normalized_path,
                resolved_path=actual_path,
                blob_sha=str(payload.get("sha")) if payload.get("sha") else None,
            )

    reported_size = payload.get("size")
    if isinstance(reported_size, int) and reported_size > MAX_FILE_SIZE_BYTES:
        raise FileTooLargeError(
            f"File '{normalized_path}' ({reported_size} bytes) exceeds the "
            f"{MAX_FILE_SIZE_BYTES // 1024} KB limit."
        )

    encoding = str(payload.get("encoding", "")).lower()
    raw_content = payload.get("content")

    if encoding == "none":
        raise FileTooLargeError(
            f"File '{normalized_path}' is too large for the GitHub Contents API."
        )

    if reported_size == 0 and (raw_content is None or raw_content == ""):
        raw_bytes = b""
    elif encoding == "base64" and isinstance(raw_content, str):
        compact = "".join(raw_content.split())
        try:
            raw_bytes = base64.b64decode(compact, validate=True)
        except Exception as exc:
            raise UnsupportedFileError(
                f"GitHub returned invalid base64 content for '{normalized_path}'."
            ) from exc
    else:
        raise UnsupportedFileError(
            f"File '{normalized_path}' could not be retrieved as supported base64 text."
        )

    actual_size = len(raw_bytes)
    if actual_size > MAX_FILE_SIZE_BYTES:
        raise FileTooLargeError(
            f"File '{normalized_path}' ({actual_size} bytes) exceeds the "
            f"{MAX_FILE_SIZE_BYTES // 1024} KB limit."
        )

    if _is_probably_binary_bytes(raw_bytes):
        raise UnsupportedFileError(
            f"File '{normalized_path}' appears to be binary and is not supported."
        )

    try:
        decoded_text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise UnsupportedFileError(
            f"File '{normalized_path}' is not valid UTF-8 text."
        ) from exc

    blob_sha = payload.get("sha")
    if not isinstance(blob_sha, str) or not blob_sha.strip():
        raise GitHubServiceError(
            f"GitHub did not return a blob SHA for '{normalized_path}'.",
            status_code=502,
        )

    record = RepoFileContent(
        owner=clean_owner,
        repo=clean_repo,
        repository=f"{clean_owner}/{clean_repo}",
        commit_sha=clean_sha,
        path=normalized_path,
        name=normalized_path.rsplit("/", 1)[-1],
        blob_sha=blob_sha.strip().lower(),
        size_bytes=actual_size,
        html_url=str(payload.get("html_url") or ""),
        encoding="utf-8",
        line_count=len(decoded_text.splitlines()),
        content=decoded_text,
        cached=False,
    )
    _file_cache.set(cache_key, record)
    return record


async def fetch_files_for_context(
    owner: str,
    repo: str,
    commit_sha: str,
    file_paths: list[str],
    *,
    client: httpx.AsyncClient | None = None,
) -> RepoContextBundle:
    """Fetch 1–3 unique UTF-8 files at one commit SHA, enforcing the 250 KB total limit."""
    clean_owner, clean_repo = validate_repo_slug(owner, repo)
    clean_sha = validate_commit_sha(commit_sha)

    if not file_paths:
        raise InvalidRepositoryPathError("At least one file path must be selected.")
    if len(file_paths) > MAX_FILES_PER_SESSION:
        raise ContextLimitExceededError(
            f"A maximum of {MAX_FILES_PER_SESSION} files may be selected per session."
        )

    normalized_paths: list[str] = []
    seen: set[str] = set()
    for raw in file_paths:
        norm = validate_repo_path(raw)
        if norm in seen:
            raise InvalidRepositoryPathError(f"Duplicate file path selected: '{norm}'.")
        seen.add(norm)
        normalized_paths.append(norm)

    files: list[RepoFileContent] = []
    total_bytes = 0

    async def _load_all(active_client: httpx.AsyncClient) -> None:
        nonlocal total_bytes
        for path in normalized_paths:
            file_rec = await fetch_file_at_commit(
                clean_owner,
                clean_repo,
                clean_sha,
                path,
                client=active_client,
            )
            total_bytes += file_rec.size_bytes
            if total_bytes > MAX_TOTAL_CONTEXT_BYTES:
                raise ContextLimitExceededError(
                    f"Combined file size exceeds the {MAX_TOTAL_CONTEXT_BYTES // 1024} KB "
                    "total context limit."
                )
            files.append(file_rec)

    if client is not None:
        await _load_all(client)
    else:
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as local_client:
            await _load_all(local_client)

    return RepoContextBundle(
        owner=clean_owner,
        repo=clean_repo,
        repository=f"{clean_owner}/{clean_repo}",
        commit_sha=clean_sha,
        files=files,
        total_bytes=total_bytes,
    )
