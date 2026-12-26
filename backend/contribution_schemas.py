"""Strict Pydantic schemas for Phase 8 Contribution Preparation & Validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.repo_content_service import MAX_FILES_PER_SESSION
from backend.suggestion_schemas import ChangeType

WorkspaceStatus = Literal["active", "cleaned", "failed"]
OverallPrepStatus = Literal["prepared", "prepared_with_warnings", "blocked", "failed"]
ValidationStatus = Literal["passed", "failed", "skipped", "unsupported", "not_run"]
ValidationCategory = Literal["integrity", "syntax", "project_tests"]


# ---------------------------------------------------------------------------
# Strict Request Schemas (never accept approval status or file contents)
# ---------------------------------------------------------------------------


class PrepareContributionRequest(BaseModel):
    """Request to prepare explicitly approved suggestions in an isolated workspace.

    Remote snapshot verification against the immutable commit SHA and original
    blob SHA is always mandatory and cannot be disabled by the client.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: int = Field(..., ge=1)
    suggestion_ids: list[int] = Field(
        ..., min_length=1, max_length=MAX_FILES_PER_SESSION
    )

    @field_validator("suggestion_ids")
    @classmethod
    def check_unique_positive_ids(cls, values: list[int]) -> list[int]:
        seen: set[int] = set()
        normalized: list[int] = []
        for item in values:
            if item < 1:
                raise ValueError("All suggestion IDs must be positive integers.")
            if item in seen:
                raise ValueError(f"Duplicate suggestion ID '{item}' is not allowed.")
            seen.add(item)
            normalized.append(item)
        return normalized


class ValidateContributionRequest(BaseModel):
    """Request to run validation checks on an existing prepared workspace."""

    model_config = ConfigDict(extra="forbid")

    run_project_tests: bool = False


# ---------------------------------------------------------------------------
# Response Schemas (never expose internal OS filesystem paths or secrets)
# ---------------------------------------------------------------------------


class ApprovedSuggestionSummary(BaseModel):
    """Approved Phase 7 suggestion eligible for Phase 8 preparation."""

    id: int
    session_id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    base_ref: str
    base_commit_sha: str
    file_path: str
    change_type: ChangeType
    original_blob_sha: str | None = None
    approved_content_sha256: str | None = None
    decided_at: str | None = None
    decision_note: str | None = None


class PreparedFileReport(BaseModel):
    """Authoritative metadata, contents, and diff for one prepared file."""

    id: int
    suggestion_id: int
    file_path: str
    change_type: ChangeType
    original_blob_sha: str | None = None
    approved_content_sha256: str
    original_content: str | None = None
    proposed_content: str
    unified_diff: str
    lines_added: int
    lines_removed: int
    size_bytes: int


class ValidationCheckResult(BaseModel):
    """Single deterministic validation result."""

    id: int | None = None
    check_name: str
    category: ValidationCategory
    file_path: str | None = None
    status: ValidationStatus
    message: str
    duration_ms: int | None = None
    executed_at: str


class IntegritySummary(BaseModel):
    """Truthful integrity and isolation checklist for a preparation."""

    approval_verified: bool
    snapshot_verified: bool
    workspace_isolated: bool
    original_repo_preserved: bool


class ContributionPreparationSummary(BaseModel):
    """Lightweight summary row for listing a user's contribution preparations."""

    id: int
    session_id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    base_commit_sha: str
    workspace_status: WorkspaceStatus
    overall_status: OverallPrepStatus
    file_count: int
    lines_added: int
    lines_removed: int
    passed_checks: int
    failed_checks: int
    skipped_or_unsupported_checks: int
    created_at: str
    updated_at: str


class ContributionPreparationDetail(BaseModel):
    """Complete Phase 8 contribution report for human review."""

    id: int
    session_id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    base_ref: str
    base_commit_sha: str
    workspace_key: str
    workspace_status: WorkspaceStatus
    overall_status: OverallPrepStatus
    integrity: IntegritySummary
    warnings: list[str] = Field(default_factory=list)
    files: list[PreparedFileReport] = Field(default_factory=list)
    validation_checks: list[ValidationCheckResult] = Field(default_factory=list)
    total_lines_added: int = 0
    total_lines_removed: int = 0
    created_at: str
    updated_at: str


class ContributionDiffFile(BaseModel):
    file_path: str
    change_type: ChangeType
    lines_added: int
    lines_removed: int
    unified_diff: str


class ContributionDiffResponse(BaseModel):
    preparation_id: int
    repository: str
    base_commit_sha: str
    total_lines_added: int
    total_lines_removed: int
    files: list[ContributionDiffFile]
