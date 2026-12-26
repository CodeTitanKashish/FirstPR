"""Isolated workspace preparation and safe validation engine (Phase 8).

Security guarantees:
- All prepared files live strictly inside an isolated managed temp root outside
  the FirstPR source tree and outside any target repository.
- Never modifies original target repositories; never creates commits, pushes,
  branches, or pull requests.
- Enforces path traversal checks, symlink rejection, sensitive/binary blocking,
  file-count/size limits, and exclusive creation (never silently overwrites).
- Syntax checks use safe AST/JSON parsing or isolated `node --check` with no
  inherited secrets and a strict timeout.
- Arbitrary repository test scripts are NEVER executed automatically.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import posixpath
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import BASE_DIR
from backend.contribution_schemas import (
    OverallPrepStatus,
    ValidationCheckResult,
)
from backend.repo_content_service import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_PER_SESSION,
    MAX_TOTAL_CONTEXT_BYTES,
    InvalidRepositoryPathError,
    is_binary_extension,
    is_sensitive_path,
    validate_repo_path,
)
from backend.suggestion_schemas import normalize_line_endings

# Dedicated managed root outside the FirstPR project directory.
WORKSPACE_ROOT_DIR = (Path(tempfile.gettempdir()) / "firstpr_contributions").resolve()
JS_SYNTAX_TIMEOUT_SECONDS = 5.0


class ContributionWorkspaceError(Exception):
    """Domain error for Phase 8 workspace isolation, integrity, or validation failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        file_path: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.file_path = file_path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def count_diff_lines(unified_diff: str) -> tuple[int, int]:
    """Count added and removed lines from a canonical unified diff."""
    added = 0
    removed = 0
    for line in unified_diff.splitlines():
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def generate_workspace_key() -> str:
    """Return an opaque identifier used for an isolated workspace directory."""
    return uuid.uuid4().hex


def _is_safe_workspace_key(workspace_key: str) -> bool:
    if not isinstance(workspace_key, str) or len(workspace_key) != 32:
        return False
    return all(ch in "0123456789abcdef" for ch in workspace_key)


def get_workspace_root() -> Path:
    """Return and ensure the isolated managed root directory."""
    root = WORKSPACE_ROOT_DIR.resolve()
    project_root = BASE_DIR.resolve()
    if root == project_root or project_root in root.parents:
        raise ContributionWorkspaceError(
            "Contribution workspace root must be isolated outside the FirstPR project directory.",
            status_code=500,
        )
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(root, 0o700)
        except OSError:
            pass
    return root


def resolve_workspace_dir(workspace_key: str) -> Path:
    """Resolve an isolated workspace directory strictly under WORKSPACE_ROOT_DIR."""
    if not _is_safe_workspace_key(workspace_key):
        raise ContributionWorkspaceError("Invalid workspace identifier.", status_code=400)
    root = get_workspace_root()
    candidate = (root / workspace_key).resolve()
    if candidate.parent != root or candidate == root:
        raise ContributionWorkspaceError(
            "Workspace path escaped the isolated root directory.",
            status_code=400,
        )
    return candidate


def _resolve_safe_file_target(workspace_dir: Path, raw_path: str) -> tuple[str, Path]:
    """Validate a repo-relative path and ensure its resolved path stays inside workspace_dir."""
    try:
        norm_path = validate_repo_path(raw_path)
    except InvalidRepositoryPathError as exc:
        raise ContributionWorkspaceError(
            exc.message, status_code=400, file_path=raw_path
        ) from exc

    if is_sensitive_path(norm_path):
        raise ContributionWorkspaceError(
            f"Sensitive path '{norm_path}' is blocked from contribution preparation.",
            status_code=403,
            file_path=norm_path,
        )

    if is_binary_extension(norm_path):
        raise ContributionWorkspaceError(
            f"Binary file '{norm_path}' is not supported for contribution preparation.",
            status_code=415,
            file_path=norm_path,
        )

    ws_resolved = workspace_dir.resolve()
    target = ws_resolved.joinpath(*norm_path.split("/"))

    # Reject symlinks (including dangling symlinks) anywhere along the target path.
    current = ws_resolved
    for segment in norm_path.split("/"):
        current = current / segment
        if current.is_symlink():
            raise ContributionWorkspaceError(
                f"Symlink path '{norm_path}' is not allowed in the isolated workspace.",
                status_code=400,
                file_path=norm_path,
            )

    target_resolved = target.resolve()
    try:
        target_resolved.relative_to(ws_resolved)
    except ValueError as exc:
        raise ContributionWorkspaceError(
            f"Target path '{norm_path}' escaped the isolated workspace.",
            status_code=400,
            file_path=norm_path,
        ) from exc

    return norm_path, target_resolved


def cleanup_workspace(workspace_key: str) -> bool:
    """Safely remove an isolated workspace directory inside the managed root."""
    if not _is_safe_workspace_key(workspace_key):
        return False
    try:
        ws_dir = resolve_workspace_dir(workspace_key)
    except ContributionWorkspaceError:
        return False

    if not ws_dir.exists():
        return True
    if ws_dir.is_symlink():
        ws_dir.unlink(missing_ok=True)
        return True

    shutil.rmtree(ws_dir, ignore_errors=False)
    return not ws_dir.exists()


def materialize_workspace(
    workspace_key: str,
    files: list[dict[str, Any]],
) -> Path:
    """Write verified approved file contents into a fresh isolated workspace.

    Each entry in `files` must contain: `file_path`, `proposed_content`.
    Uses exclusive file creation (`xb`) so existing files are never overwritten.
    Cleans up the entire workspace on any error.
    """
    if not files:
        raise ContributionWorkspaceError("No approved files to prepare.", status_code=400)
    if len(files) > MAX_FILES_PER_SESSION:
        raise ContributionWorkspaceError(
            f"Cannot prepare more than {MAX_FILES_PER_SESSION} files per contribution.",
            status_code=413,
        )

    ws_dir = resolve_workspace_dir(workspace_key)
    if ws_dir.exists():
        raise ContributionWorkspaceError(
            "Workspace identifier collision detected.", status_code=409
        )

    seen_paths: set[str] = set()
    total_bytes = 0

    try:
        ws_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
        if os.name == "posix":
            try:
                os.chmod(ws_dir, 0o700)
            except OSError:
                pass

        for item in files:
            raw_path = str(item["file_path"])
            content = str(item["proposed_content"])

            norm_path, target_path = _resolve_safe_file_target(ws_dir, raw_path)
            if norm_path.lower() in seen_paths:
                raise ContributionWorkspaceError(
                    f"Conflicting duplicate file path '{norm_path}'.",
                    status_code=409,
                    file_path=norm_path,
                )
            seen_paths.add(norm_path.lower())

            if "\x00" in content:
                raise ContributionWorkspaceError(
                    f"File '{norm_path}' contains disallowed null bytes.",
                    status_code=415,
                    file_path=norm_path,
                )

            normalized_content = normalize_line_endings(content)
            encoded = normalized_content.encode("utf-8")
            if len(encoded) > MAX_FILE_SIZE_BYTES:
                raise ContributionWorkspaceError(
                    f"File '{norm_path}' exceeds the {MAX_FILE_SIZE_BYTES // 1024} KB limit.",
                    status_code=413,
                    file_path=norm_path,
                )
            total_bytes += len(encoded)
            if total_bytes > MAX_TOTAL_CONTEXT_BYTES:
                raise ContributionWorkspaceError(
                    f"Total prepared content exceeds the {MAX_TOTAL_CONTEXT_BYTES // 1024} KB limit.",
                    status_code=413,
                    file_path=norm_path,
                )

            target_path.parent.mkdir(parents=True, exist_ok=True)
            with open(target_path, "xb") as fh:
                fh.write(encoded)

        return ws_dir
    except Exception:
        # Clean up incomplete workspace output safely on any failure.
        try:
            cleanup_workspace(workspace_key)
        except OSError:
            pass
        raise


def _check_js_syntax(file_path: Path, cwd: Path) -> tuple[str, str, int]:
    """Run `node --check` in a minimal, secret-free environment with strict timeout."""
    node_bin = shutil.which("node")
    if not node_bin:
        return (
            "unsupported",
            "Node.js runtime is unavailable for JavaScript syntax checking.",
            0,
        )

    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "SystemRoot": os.environ.get("SystemRoot", ""),
    }
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [node_bin, "--check", str(file_path)],
            cwd=str(cwd),
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=JS_SYNTAX_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        elapsed = int((time.monotonic() - started) * 1000)
        return ("failed", "JavaScript syntax check timed out.", elapsed)
    except OSError as exc:
        elapsed = int((time.monotonic() - started) * 1000)
        return ("unsupported", f"Could not invoke Node.js syntax check: {exc}", elapsed)

    elapsed = int((time.monotonic() - started) * 1000)
    if proc.returncode == 0:
        return ("passed", "JavaScript syntax check passed (`node --check`).", elapsed)

    err_line = (proc.stderr or proc.stdout or "Syntax error").strip().splitlines()
    first_err = err_line[0][:240] if err_line else "Syntax error"
    return ("failed", f"JavaScript syntax error: {first_err}", elapsed)


def validate_prepared_workspace(
    workspace_key: str,
    files: list[dict[str, Any]],
    *,
    run_project_tests: bool = False,
) -> tuple[list[ValidationCheckResult], list[str]]:
    """Run deterministic integrity and syntax checks on an isolated workspace.

    Never executes arbitrary repository test scripts. Returns (checks, warnings).
    """
    now = utc_now_iso()
    checks: list[ValidationCheckResult] = []
    warnings: list[str] = []

    try:
        ws_dir = resolve_workspace_dir(workspace_key)
    except ContributionWorkspaceError as exc:
        checks.append(
            ValidationCheckResult(
                check_name="workspace_root_isolation",
                category="integrity",
                status="failed",
                message=exc.message,
                duration_ms=0,
                executed_at=now,
            )
        )
        return checks, [exc.message]

    if not ws_dir.exists() or not ws_dir.is_dir():
        msg = "Isolated workspace is no longer present (cleaned or missing)."
        checks.append(
            ValidationCheckResult(
                check_name="workspace_presence",
                category="integrity",
                status="failed",
                message=msg,
                duration_ms=0,
                executed_at=now,
            )
        )
        return checks, [msg]

    # A. File integrity checks
    expected_paths: set[str] = set()
    for item in files:
        file_path = str(item["file_path"])
        proposed_content = normalize_line_endings(str(item["proposed_content"]))
        expected_bytes = proposed_content.encode("utf-8")
        expected_sha256 = hashlib.sha256(expected_bytes).hexdigest()

        started = time.monotonic()
        try:
            norm_path, target_path = _resolve_safe_file_target(ws_dir, file_path)
            expected_paths.add(norm_path)
        except ContributionWorkspaceError as exc:
            checks.append(
                ValidationCheckResult(
                    check_name="file_integrity",
                    category="integrity",
                    file_path=file_path,
                    status="failed",
                    message=exc.message,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    executed_at=now,
                )
            )
            continue

        if not target_path.exists() or not target_path.is_file():
            checks.append(
                ValidationCheckResult(
                    check_name="file_integrity",
                    category="integrity",
                    file_path=norm_path,
                    status="failed",
                    message="Prepared file is missing from the isolated workspace.",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    executed_at=now,
                )
            )
            continue

        actual_bytes = target_path.read_bytes()
        actual_sha256 = hashlib.sha256(actual_bytes).hexdigest()
        elapsed = int((time.monotonic() - started) * 1000)
        if actual_sha256 != expected_sha256:
            checks.append(
                ValidationCheckResult(
                    check_name="file_integrity",
                    category="integrity",
                    file_path=norm_path,
                    status="failed",
                    message="Prepared file content does not match the approved SHA-256.",
                    duration_ms=elapsed,
                    executed_at=now,
                )
            )
        else:
            checks.append(
                ValidationCheckResult(
                    check_name="file_integrity",
                    category="integrity",
                    file_path=norm_path,
                    status="passed",
                    message=f"Matches approved content ({len(actual_bytes)} bytes).",
                    duration_ms=elapsed,
                    executed_at=now,
                )
            )

    # Verify no unapproved files exist inside the workspace.
    started = time.monotonic()
    actual_rel_paths: set[str] = set()
    symlink_found = False
    for root, dirs, filenames in os.walk(ws_dir, followlinks=False):
        root_path = Path(root)
        for d in dirs:
            if (root_path / d).is_symlink():
                symlink_found = True
        for fn in filenames:
            p = root_path / fn
            if p.is_symlink():
                symlink_found = True
            rel = p.relative_to(ws_dir).as_posix()
            actual_rel_paths.add(rel)

    unexpected = sorted(actual_rel_paths - expected_paths)
    elapsed = int((time.monotonic() - started) * 1000)
    if symlink_found:
        checks.append(
            ValidationCheckResult(
                check_name="no_unexpected_files",
                category="integrity",
                status="failed",
                message="Unexpected symlink detected inside the isolated workspace.",
                duration_ms=elapsed,
                executed_at=now,
            )
        )
    elif unexpected:
        checks.append(
            ValidationCheckResult(
                check_name="no_unexpected_files",
                category="integrity",
                status="failed",
                message=f"Unexpected unapproved file(s) found: {', '.join(unexpected[:5])}.",
                duration_ms=elapsed,
                executed_at=now,
            )
        )
    else:
        checks.append(
            ValidationCheckResult(
                check_name="no_unexpected_files",
                category="integrity",
                status="passed",
                message="Only approved files exist in the isolated workspace.",
                duration_ms=elapsed,
                executed_at=now,
            )
        )

    # B. Deterministic syntax validation
    for item in files:
        file_path = str(item["file_path"])
        try:
            norm_path, target_path = _resolve_safe_file_target(ws_dir, file_path)
        except ContributionWorkspaceError:
            continue
        if not target_path.exists() or not target_path.is_file():
            continue

        _, ext = posixpath.splitext(norm_path.lower())
        if ext in (".py", ".pyi"):
            started = time.monotonic()
            try:
                source_text = target_path.read_text(encoding="utf-8")
                ast.parse(source_text, filename=norm_path)
                status = "passed"
                message = "Python syntax check passed (ast.parse)."
            except SyntaxError as exc:
                status = "failed"
                message = f"Python syntax error at line {exc.lineno}: {exc.msg}."
            elapsed = int((time.monotonic() - started) * 1000)
            checks.append(
                ValidationCheckResult(
                    check_name="syntax_check",
                    category="syntax",
                    file_path=norm_path,
                    status=status,
                    message=message,
                    duration_ms=elapsed,
                    executed_at=now,
                )
            )
        elif ext == ".json":
            started = time.monotonic()
            try:
                json.loads(target_path.read_text(encoding="utf-8"))
                status = "passed"
                message = "JSON syntax check passed."
            except json.JSONDecodeError as exc:
                status = "failed"
                message = f"JSON syntax error at line {exc.lineno}, col {exc.colno}: {exc.msg}."
            elapsed = int((time.monotonic() - started) * 1000)
            checks.append(
                ValidationCheckResult(
                    check_name="syntax_check",
                    category="syntax",
                    file_path=norm_path,
                    status=status,
                    message=message,
                    duration_ms=elapsed,
                    executed_at=now,
                )
            )
        elif ext in (".js", ".mjs", ".cjs"):
            status, message, elapsed = _check_js_syntax(target_path, ws_dir)
            checks.append(
                ValidationCheckResult(
                    check_name="syntax_check",
                    category="syntax",
                    file_path=norm_path,
                    status=status,
                    message=message,
                    duration_ms=elapsed,
                    executed_at=now,
                )
            )
            if status == "unsupported":
                warnings.append(f"{norm_path}: {message}")
        else:
            msg = f"No built-in syntax checker available for '{ext or 'no extension'}' files."
            checks.append(
                ValidationCheckResult(
                    check_name="syntax_check",
                    category="syntax",
                    file_path=norm_path,
                    status="unsupported",
                    message=msg,
                    duration_ms=0,
                    executed_at=now,
                )
            )
            warnings.append(f"{norm_path}: {msg}")

    # C. Project tests (never run automatically; never execute untrusted repo scripts)
    if run_project_tests:
        msg = (
            "Project test execution is unsupported in this environment because "
            "sandboxed container isolation is unavailable. Run tests manually in your own clone."
        )
        checks.append(
            ValidationCheckResult(
                check_name="project_test_suite",
                category="project_tests",
                status="unsupported",
                message=msg,
                duration_ms=0,
                executed_at=now,
            )
        )
        warnings.append(msg)
    else:
        checks.append(
            ValidationCheckResult(
                check_name="project_test_suite",
                category="project_tests",
                status="not_run",
                message="Project tests were not requested. Arbitrary repository scripts are never run automatically.",
                duration_ms=0,
                executed_at=now,
            )
        )

    return checks, warnings


def derive_overall_status(
    checks: list[ValidationCheckResult],
    warnings: list[str],
) -> OverallPrepStatus:
    """Compute a truthful overall preparation status from validation checks."""
    if any(c.status == "failed" for c in checks):
        return "failed"
    if warnings or any(c.status in ("skipped", "unsupported") for c in checks):
        return "prepared_with_warnings"
    return "prepared"


class ephemeral_workspace:
    """Context manager creating a cloud-compute temp workspace removed in __exit__."""

    def __init__(self, files: list[dict[str, Any]]) -> None:
        self._files = files
        self.workspace_key = generate_workspace_key()
        self.path: Path | None = None

    def __enter__(self) -> tuple[str, Path]:
        self.path = materialize_workspace(self.workspace_key, self._files)
        return self.workspace_key, self.path

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        cleanup_workspace(self.workspace_key)
