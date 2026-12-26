"""Strict Pydantic schemas for Pull Request Preparation & Review."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.pr_service import validate_branch_name
from backend.suggestion_schemas import ChangeType

PRPackageStatus = Literal["draft", "approved", "rejected", "stale"]
PRDecision = Literal["approved", "rejected"]


# ---------------------------------------------------------------------------
# Strict Request Schemas (never accept hashes, approval status, or file text)
# ---------------------------------------------------------------------------


class CreatePRPreparationRequest(BaseModel):
    """Client request to build a draft PR package from a verified preparation."""

    model_config = ConfigDict(extra="forbid")

    preparation_id: int = Field(..., ge=1)
    proposed_branch_name: str | None = Field(default=None, max_length=150)
    pr_title: str | None = Field(default=None, min_length=1, max_length=200)
    pr_body: str | None = Field(default=None, min_length=1, max_length=8000)

    @field_validator("proposed_branch_name")
    @classmethod
    def check_branch_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_branch_name(value)

    @field_validator("pr_title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("PR title must not be empty.")
        return cleaned

    @field_validator("pr_body")
    @classmethod
    def clean_body(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("PR description must not be empty.")
        return cleaned


class UpdatePRPreparationRequest(BaseModel):
    """Edit user-editable PR package metadata while status is 'draft'."""

    model_config = ConfigDict(extra="forbid")

    proposed_branch_name: str | None = Field(default=None, max_length=150)
    pr_title: str | None = Field(default=None, min_length=1, max_length=200)
    pr_body: str | None = Field(default=None, min_length=1, max_length=8000)

    @field_validator("proposed_branch_name")
    @classmethod
    def check_branch_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_branch_name(value)

    @field_validator("pr_title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("PR title must not be empty.")
        return cleaned

    @field_validator("pr_body")
    @classmethod
    def clean_body(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("PR description must not be empty.")
        return cleaned


class PRPreparationDecisionRequest(BaseModel):
    """Explicit human approval or rejection bound to the backend package SHA-256."""

    model_config = ConfigDict(extra="forbid")

    decision: PRDecision
    confirm_package_sha256: str = Field(..., min_length=64, max_length=64)
    approval_note: str | None = Field(default=None, max_length=500)

    @field_validator("confirm_package_sha256")
    @classmethod
    def check_sha256(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if len(cleaned) != 64 or not all(ch in "0123456789abcdef" for ch in cleaned):
            raise ValueError("Expected a valid 64-character hexadecimal SHA-256 digest.")
        return cleaned

    @field_validator("approval_note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


# ---------------------------------------------------------------------------
# Response Schemas
# ---------------------------------------------------------------------------


class EligiblePreparationSummary(BaseModel):
    """Verified contribution preparation eligible for PR package creation."""

    id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    base_ref: str
    base_commit_sha: str
    overall_status: str
    file_count: int
    lines_added: int
    lines_removed: int
    created_at: str


class PRFileSummary(BaseModel):
    """Prepared file metadata and diff included in a PR package."""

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


class PRIntegrityChecklist(BaseModel):
    """Truthful integrity state for a PR preparation package."""

    parent_status_eligible: bool
    approval_verified: bool
    snapshot_verified: bool
    workspace_isolated: bool
    workspace_files_verified: bool
    package_hash_valid: bool
    github_writes_performed: bool = False


class PRPreparationSummary(BaseModel):
    """Lightweight summary row for listing a user's PR preparation packages."""

    id: int
    preparation_id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    base_ref: str
    base_commit_sha: str
    proposed_branch_name: str
    pr_title: str
    package_sha256: str
    status: PRPackageStatus
    file_count: int
    lines_added: int
    lines_removed: int
    created_at: str
    updated_at: str


class PRPreparationDetail(BaseModel):
    """Complete PR preparation package for review (never performs GitHub writes)."""

    id: int
    preparation_id: int
    owner: str
    repo: str
    repository: str
    issue_number: int
    issue_title: str
    base_ref: str
    base_commit_sha: str
    proposed_branch_name: str
    pr_title: str
    pr_body: str
    package_sha256: str
    status: PRPackageStatus
    approval_note: str | None = None
    approved_at: str | None = None
    integrity: PRIntegrityChecklist
    files: list[PRFileSummary] = Field(default_factory=list)
    total_lines_added: int = 0
    total_lines_removed: int = 0
    created_at: str
    updated_at: str
