"""Deterministic PR package generation, branch validation, and integrity hashing."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from backend.suggestion_schemas import normalize_line_endings

_BRANCH_ALLOWED_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")
_SHELL_META_CHARS = frozenset(";|&$`<>(){}[]!\"'\\*?~^:")
_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
MAX_BRANCH_LENGTH = 150


def validate_branch_name(raw_branch: str) -> str:
    """Strictly validate a proposed Git branch name without invoking git or shell."""
    if not isinstance(raw_branch, str):
        raise ValueError("Branch name must be a string.")

    branch = raw_branch.strip()
    if not branch or len(branch) > MAX_BRANCH_LENGTH:
        raise ValueError(
            f"Branch name must be between 1 and {MAX_BRANCH_LENGTH} characters."
        )
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in branch):
        raise ValueError("Branch name must not contain spaces or control characters.")
    if any(ch in _SHELL_META_CHARS for ch in branch):
        raise ValueError("Branch name contains disallowed shell or special characters.")
    if any(seq in branch for seq in ("..", "//", "@{", ".lock")):
        raise ValueError("Branch name contains disallowed Git reference sequences.")
    if branch.startswith(("/", ".", "-")) or branch.endswith(("/", ".")):
        raise ValueError("Branch name has invalid leading or trailing characters.")
    if not _BRANCH_ALLOWED_RE.match(branch):
        raise ValueError("Branch name contains unsupported characters.")

    for part in branch.split("/"):
        if not part or part.startswith(".") or part.endswith(".") or part.endswith(".lock"):
            raise ValueError("Branch name contains an invalid path component.")

    return branch


def generate_branch_name(issue_number: int, issue_title: str) -> str:
    """Generate a deterministic, valid branch name such as firstpr/issue-123-fix-bug."""
    slug = _SLUG_NON_ALNUM_RE.sub("-", (issue_title or "").lower()).strip("-")
    slug = slug[:48].strip("-") or "update"
    candidate = f"firstpr/issue-{int(issue_number)}-{slug}"
    return validate_branch_name(candidate)


def generate_pr_title(issue_number: int, issue_title: str) -> str:
    """Generate a concise, grounded PR title referencing the issue."""
    clean_title = " ".join((issue_title or "").split()).strip()
    if not clean_title:
        clean_title = f"Address issue #{int(issue_number)}"
    candidate = f"Fix #{int(issue_number)}: {clean_title}"
    if len(candidate) > 200:
        candidate = candidate[:197].rstrip() + "..."
    return candidate


def generate_pr_body(
    *,
    owner: str,
    repo: str,
    issue_number: int,
    issue_title: str,
    base_ref: str,
    base_commit_sha: str,
    files: list[dict[str, Any]],
    validation_checks: list[dict[str, Any]],
) -> str:
    """Generate a truthful, structured Markdown PR description from verified facts only."""
    total_added = sum(int(f.get("lines_added", 0)) for f in files)
    total_removed = sum(int(f.get("lines_removed", 0)) for f in files)

    file_lines = [
        f"- `{f['file_path']}` ({f['change_type']}, +{f['lines_added']} / -{f['lines_removed']})"
        for f in files
    ] or ["- (None)"]

    check_lines: list[str] = []
    for chk in validation_checks:
        label = chk["check_name"]
        if chk.get("file_path"):
            label = f"{label} ({chk['file_path']})"
        check_lines.append(f"- **{chk['status'].upper()}** — `{label}`: {chk['message']}")
    if not check_lines:
        check_lines.append("- **NOT_RUN** — No validation results recorded.")

    sections = [
        "## Summary",
        f"Prepared proposed changes for **{owner}/{repo}#{issue_number}** (`{base_ref}` @ `{base_commit_sha[:7]}`).",
        "",
        "## Problem Addressed",
        f"Addresses issue #{issue_number}: {issue_title}.",
        "",
        "## Proposed Changes",
        f"Modifies or creates {len(files)} file(s) (+{total_added} / -{total_removed} lines) based on explicitly approved suggestions.",
        "",
        "## Files Changed",
        *file_lines,
        "",
        "## Validation Performed",
        "Results below reflect only checks actually executed in the isolated preparation workspace:",
        *check_lines,
        "",
        "> **Note:** Project test suites were not run automatically and CI checks have not been executed.",
        "",
        f"Closes #{issue_number}",
    ]
    return "\n".join(sections)


def compute_package_sha256(
    *,
    preparation_id: int,
    owner: str,
    repo: str,
    issue_number: int,
    base_ref: str,
    base_commit_sha: str,
    proposed_branch_name: str,
    pr_title: str,
    pr_body: str,
    files: list[dict[str, Any]],
) -> str:
    """Compute a deterministic, tamper-evident SHA-256 digest for the PR package."""
    ordered_files = sorted(
        (
            {
                "file_path": str(f["file_path"]),
                "approved_content_sha256": str(f["approved_content_sha256"]).strip().lower(),
            }
            for f in files
        ),
        key=lambda item: item["file_path"],
    )
    canonical_payload = {
        "preparation_id": int(preparation_id),
        "owner": str(owner),
        "repo": str(repo),
        "issue_number": int(issue_number),
        "base_ref": str(base_ref),
        "base_commit_sha": str(base_commit_sha).strip().lower(),
        "proposed_branch_name": str(proposed_branch_name),
        "pr_title": normalize_line_endings(str(pr_title)),
        "pr_body": normalize_line_endings(str(pr_body)),
        "files": ordered_files,
    }
    serialized = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()
