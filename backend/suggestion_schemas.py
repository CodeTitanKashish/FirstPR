"""Strict Pydantic schemas and integrity helpers for Phase 7 Code Suggestions."""

from __future__ import annotations

import difflib
import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.repo_content_service import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_PER_SESSION,
    InvalidRepositoryPathError,
    is_binary_extension,
    is_sensitive_path,
    validate_commit_sha,
    validate_repo_path,
    validate_repo_slug,
)

# Phase 7 supports modify and create proposals only; delete proposals are blocked.
ChangeType = Literal["modify", "create"]
DecisionStatus = Literal["pending", "approved", "rejected"]
HumanDecision = Literal["approved", "rejected"]


def normalize_line_endings(text: str) -> str:
    """Normalize CRLF/CR line endings to LF for deterministic diffs and hashes."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def compute_unified_diff(
    file_path: str,
    original_content: str | None,
    proposed_content: str,
    change_type: ChangeType,
) -> str:
    """Compute a canonical unified diff server-side using Python's difflib.

    Raises ValueError if a 'modify' proposal produces an empty (no-op) diff.
    """
    norm_path = validate_repo_path(file_path)
    norm_proposed = normalize_line_endings(proposed_content)
    proposed_lines = norm_proposed.splitlines(keepends=True)

    if change_type == "create":
        original_lines: list[str] = []
        from_file = "/dev/null"
    else:
        norm_original = normalize_line_endings(original_content or "")
        if norm_original == norm_proposed:
            raise ValueError(
                f"Proposed content for '{norm_path}' is identical to the original file."
            )
        original_lines = norm_original.splitlines(keepends=True)
        from_file = f"a/{norm_path}"

    diff_lines = list(
        difflib.unified_diff(
            original_lines,
            proposed_lines,
            fromfile=from_file,
            tofile=f"b/{norm_path}",
            lineterm="\n",
        )
    )
    return "".join(diff_lines)


def compute_approval_sha256(
    *,
    base_commit_sha: str,
    file_path: str,
    original_blob_sha: str | None,
    proposed_content: str,
) -> str:
    """Compute a tamper-evident SHA-256 digest binding an approval to exact content."""
    clean_sha = validate_commit_sha(base_commit_sha)
    norm_path = validate_repo_path(file_path)
    norm_proposed = normalize_line_endings(proposed_content)
    blob_part = (original_blob_sha or "").strip().lower()

    material = f"{clean_sha}\n{norm_path}\n{blob_part}\n{norm_proposed}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


# ---------------------------------------------------------------------------
# Strict Request Schemas (extra="forbid")
# ---------------------------------------------------------------------------


class GenerateSuggestionsRequest(BaseModel):
    """Client request to generate code suggestions — identifiers and paths only."""

    model_config = ConfigDict(extra="forbid")

    owner: str = Field(..., min_length=1, max_length=100)
    repo: str = Field(..., min_length=1, max_length=100)
    issue_number: int = Field(..., ge=1)
    file_paths: list[str] = Field(..., min_length=1, max_length=MAX_FILES_PER_SESSION)
    include_readme: bool = False

    @field_validator("owner")
    @classmethod
    def check_owner(cls, value: str) -> str:
        try:
            clean_owner, _ = validate_repo_slug(value, "placeholder")
        except InvalidRepositoryPathError as exc:
            raise ValueError(exc.message) from exc
        return clean_owner

    @field_validator("repo")
    @classmethod
    def check_repo(cls, value: str) -> str:
        try:
            _, clean_repo = validate_repo_slug("placeholder", value)
        except InvalidRepositoryPathError as exc:
            raise ValueError(exc.message) from exc
        return clean_repo

    @field_validator("file_paths")
    @classmethod
    def validate_paths(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            try:
                path = validate_repo_path(raw)
            except InvalidRepositoryPathError as exc:
                raise ValueError(exc.message) from exc
            if is_sensitive_path(path):
                raise ValueError(f"Sensitive file '{path}' cannot be selected.")
            if is_binary_extension(path):
                raise ValueError(f"Binary file '{path}' cannot be selected.")
            if path in seen:
                raise ValueError(f"Duplicate file path '{path}' is not allowed.")
            seen.add(path)
            normalized.append(path)
        return normalized


class SuggestionDecisionRequest(BaseModel):
    """Explicit human approval or rejection of a single proposed code change."""

    model_config = ConfigDict(extra="forbid")

    decision: HumanDecision
    decision_note: str | None = Field(default=None, max_length=500)
    confirm_base_commit_sha: str | None = Field(default=None, min_length=40, max_length=40)
    confirm_original_blob_sha: str | None = Field(default=None, min_length=40, max_length=40)

    @field_validator("decision_note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("confirm_base_commit_sha", "confirm_original_blob_sha")
    @classmethod
    def check_sha(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return validate_commit_sha(value)
        except InvalidRepositoryPathError as exc:
            raise ValueError(exc.message) from exc


# ---------------------------------------------------------------------------
# AI Output Validation Schemas (used in Stage 3; delete is strictly forbidden)
# ---------------------------------------------------------------------------


class ProposedFileChange(BaseModel):
    """Single AI-proposed file modification or creation."""

    model_config = ConfigDict(extra="forbid")

    file_path: str = Field(..., min_length=1, max_length=500)
    change_type: ChangeType
    proposed_content: str = Field(..., min_length=0)
    explanation: str = Field(..., min_length=1, max_length=1500)
    rationale: str = Field(..., min_length=1, max_length=1500)
    risks: list[str] = Field(default_factory=list, max_length=10)
    test_guidance: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("file_path")
    @classmethod
    def check_path(cls, value: str) -> str:
        try:
            path = validate_repo_path(value)
        except InvalidRepositoryPathError as exc:
            raise ValueError(exc.message) from exc
        if is_sensitive_path(path):
            raise ValueError(f"Sensitive path '{path}' is not allowed.")
        if is_binary_extension(path):
            raise ValueError(f"Binary path '{path}' is not allowed.")
        return path

    @field_validator("proposed_content")
    @classmethod
    def check_proposed_size(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Proposed content must not contain null bytes.")
        if len(value.encode("utf-8")) > MAX_FILE_SIZE_BYTES:
            raise ValueError(
                f"Proposed file content exceeds {MAX_FILE_SIZE_BYTES // 1024} KB limit."
            )
        return value


class AIProposalPayload(BaseModel):
    """Structured AI response validated before diffs are computed."""

    model_config = ConfigDict(extra="forbid")

    overall_summary: str = Field(..., min_length=1, max_length=1500)
    limitations: str = Field(..., min_length=1, max_length=1000)
    suggestions: list[ProposedFileChange] = Field(
        default_factory=list, max_length=MAX_FILES_PER_SESSION
    )


# ---------------------------------------------------------------------------
# Response Schemas (authoritative GitHub metadata separated from AI proposals)
# ---------------------------------------------------------------------------


class GitHubIssueRef(BaseModel):
    """Authoritative GitHub issue and pinned commit metadata."""

    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    issue_updated_at: str
    base_ref: str
    base_commit_sha: str
    fetched_at: str


class CodeSuggestionItem(BaseModel):
    """Single proposed change with original snapshot, server diff, and human status."""

    id: int
    session_id: int
    file_path: str
    change_type: ChangeType
    base_commit_sha: str
    original_blob_sha: str | None = None
    original_content: str | None = None
    proposed_content: str
    unified_diff: str
    explanation: str
    rationale: str
    risks: list[str] = Field(default_factory=list)
    test_guidance: list[str] = Field(default_factory=list)
    status: DecisionStatus = "pending"
    decision_note: str | None = None
    decided_at: str | None = None
    approved_content_sha256: str | None = None
    created_at: str


class SuggestionSessionResponse(BaseModel):
    """Complete suggestion session separating authoritative GitHub facts from AI output."""

    id: int
    github_source: GitHubIssueRef
    overall_summary: str
    limitations: str
    provider: str
    model: str
    created_at: str
    suggestions: list[CodeSuggestionItem]


class SuggestionSessionSummary(BaseModel):
    """Lightweight summary row for listing a user's suggestion sessions."""

    id: int
    owner: str
    repo: str
    issue_number: int
    issue_title: str
    base_commit_sha: str
    overall_summary: str
    provider: str
    model: str
    created_at: str
    pending_count: int
    approved_count: int
    rejected_count: int


class SuggestionDecisionResponse(BaseModel):
    """Confirmation of a recorded human approval or rejection."""

    id: int
    session_id: int
    status: HumanDecision
    decision_note: str | None = None
    decided_at: str
    approved_content_sha256: str | None = None
    message: str


class SuggestionStatusResponse(BaseModel):
    """Public capability metadata for the Phase 7 suggestions feature."""

    configured: bool
    provider: str | None
    model: str | None
    require_auth: bool = True
    max_files: int
    max_file_bytes: int
    max_total_context_bytes: int
