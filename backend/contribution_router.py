"""FastAPI router for Contribution Preparation & Validation (SQLAlchemy 2 Core).

All endpoints unconditionally require authentication via `Depends(get_current_user)`.
All queries are parameterized and strictly scoped to `current_user.id`.
Internal OS filesystem paths are NEVER returned in API responses.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from backend.auth import UserPublic, get_current_user
from backend.contribution_schemas import (
    ApprovedSuggestionSummary,
    ContributionDiffFile,
    ContributionDiffResponse,
    ContributionPreparationDetail,
    ContributionPreparationSummary,
    IntegritySummary,
    PrepareContributionRequest,
    PreparedFileReport,
    ValidateContributionRequest,
    ValidationCheckResult,
)
from backend.contribution_service import (
    ContributionWorkspaceError,
    cleanup_workspace,
    count_diff_lines,
    derive_overall_status,
    ephemeral_workspace,
    generate_workspace_key,
    utc_now_iso,
    validate_prepared_workspace,
)
from backend.storage_service import (
    ObjectStorageError,
    build_user_object_key,
    get_object_storage,
    validate_object_key_for_user,
)
from backend.database import (
    code_suggestions,
    contribution_preparations,
    contribution_prepared_files,
    contribution_validation_checks,
    get_db,
    suggestion_sessions,
)
from backend.github_service import (
    REQUEST_TIMEOUT,
    GitHubServiceError,
    get_github_headers,
)
from backend.repo_content_service import (
    fetch_files_for_context,
    fetch_repository_tree,
)
from backend.suggestion_schemas import (
    compute_approval_sha256,
    normalize_line_endings,
)

router = APIRouter(prefix="/api/contributions", tags=["Contributions"])


def _parse_warnings(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except json.JSONDecodeError:
        pass
    return []


def _conflict(message: str, file_path: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"message": message}
    if file_path:
        detail["file_path"] = file_path
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _load_preparation_detail(
    conn: Connection,
    preparation_id: int,
    user_id: int,
) -> ContributionPreparationDetail:
    prep = (
        conn.execute(
            select(contribution_preparations).where(
                contribution_preparations.c.id == preparation_id,
                contribution_preparations.c.user_id == user_id,
            )
        )
        .mappings()
        .first()
    )
    if prep is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contribution preparation not found.",
        )

    file_rows = (
        conn.execute(
            select(contribution_prepared_files)
            .where(
                contribution_prepared_files.c.preparation_id == preparation_id,
                contribution_prepared_files.c.user_id == user_id,
            )
            .order_by(contribution_prepared_files.c.id.asc())
        )
        .mappings()
        .all()
    )

    check_rows = (
        conn.execute(
            select(contribution_validation_checks)
            .where(
                contribution_validation_checks.c.preparation_id == preparation_id,
                contribution_validation_checks.c.user_id == user_id,
            )
            .order_by(contribution_validation_checks.c.id.asc())
        )
        .mappings()
        .all()
    )

    files = [
        PreparedFileReport(
            id=int(r["id"]),
            suggestion_id=int(r["suggestion_id"]),
            file_path=r["file_path"],
            change_type=r["change_type"],
            original_blob_sha=r["original_blob_sha"],
            approved_content_sha256=r["approved_content_sha256"],
            original_content=r["original_content"],
            proposed_content=r["proposed_content"],
            unified_diff=r["unified_diff"],
            lines_added=int(r["lines_added"]),
            lines_removed=int(r["lines_removed"]),
            size_bytes=int(r["size_bytes"]),
        )
        for r in file_rows
    ]
    checks = [
        ValidationCheckResult(
            id=int(r["id"]),
            check_name=r["check_name"],
            category=r["category"],
            file_path=r["file_path"],
            status=r["status"],
            message=r["message"],
            duration_ms=r["duration_ms"],
            executed_at=r["executed_at"],
        )
        for r in check_rows
    ]

    return ContributionPreparationDetail(
        id=int(prep["id"]),
        session_id=int(prep["session_id"]),
        owner=prep["owner"],
        repo=prep["repo"],
        repository=f"{prep['owner']}/{prep['repo']}",
        issue_number=int(prep["issue_number"]),
        issue_title=prep["issue_title"],
        base_ref=prep["base_ref"],
        base_commit_sha=prep["base_commit_sha"],
        workspace_key=prep["workspace_key"],
        workspace_status=prep["workspace_status"],
        overall_status=prep["overall_status"],
        integrity=IntegritySummary(
            approval_verified=bool(prep["approval_verified"]),
            snapshot_verified=bool(prep["snapshot_verified"]),
            workspace_isolated=bool(prep["workspace_isolated"]),
            original_repo_preserved=bool(prep["original_repo_preserved"]),
        ),
        warnings=_parse_warnings(prep["warnings_json"]),
        files=files,
        validation_checks=checks,
        total_lines_added=sum(f.lines_added for f in files),
        total_lines_removed=sum(f.lines_removed for f in files),
        created_at=prep["created_at"],
        updated_at=prep["updated_at"],
    )


@router.get("/approved", response_model=list[ApprovedSuggestionSummary])
def list_approved_suggestions(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[ApprovedSuggestionSummary]:
    """List explicitly approved suggestions owned by the authenticated user."""
    stmt = (
        select(
            code_suggestions.c.id,
            code_suggestions.c.session_id,
            code_suggestions.c.file_path,
            code_suggestions.c.change_type,
            code_suggestions.c.original_blob_sha,
            code_suggestions.c.approved_content_sha256,
            code_suggestions.c.decided_at,
            code_suggestions.c.decision_note,
            suggestion_sessions.c.owner,
            suggestion_sessions.c.repo,
            suggestion_sessions.c.issue_number,
            suggestion_sessions.c.issue_title,
            suggestion_sessions.c.base_ref,
            suggestion_sessions.c.base_commit_sha,
        )
        .select_from(
            code_suggestions.join(
                suggestion_sessions,
                suggestion_sessions.c.id == code_suggestions.c.session_id,
            )
        )
        .where(
            code_suggestions.c.user_id == current_user.id,
            suggestion_sessions.c.user_id == current_user.id,
            code_suggestions.c.status == "approved",
        )
        .order_by(code_suggestions.c.decided_at.desc(), code_suggestions.c.id.desc())
    )
    rows = conn.execute(stmt).mappings().all()

    return [
        ApprovedSuggestionSummary(
            id=int(r["id"]),
            session_id=int(r["session_id"]),
            owner=r["owner"],
            repo=r["repo"],
            repository=f"{r['owner']}/{r['repo']}",
            issue_number=int(r["issue_number"]),
            issue_title=r["issue_title"],
            base_ref=r["base_ref"],
            base_commit_sha=r["base_commit_sha"],
            file_path=r["file_path"],
            change_type=r["change_type"],
            original_blob_sha=r["original_blob_sha"],
            approved_content_sha256=r["approved_content_sha256"],
            decided_at=r["decided_at"],
            decision_note=r["decision_note"],
        )
        for r in rows
    ]


@router.post(
    "/prepare",
    response_model=ContributionPreparationDetail,
    status_code=status.HTTP_201_CREATED,
)
async def prepare_contribution(
    payload: PrepareContributionRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> ContributionPreparationDetail:
    """Verify approved suggestions and snapshot integrity, materialize workspace, and validate."""
    # 1. Verify parent suggestion session ownership.
    session_row = (
        conn.execute(
            select(suggestion_sessions).where(
                suggestion_sessions.c.id == payload.session_id,
                suggestion_sessions.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )
    if session_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Suggestion session not found.",
        )

    # 2. Retrieve authoritative suggestions strictly scoped to session + user.
    rows = (
        conn.execute(
            select(code_suggestions)
            .where(
                code_suggestions.c.session_id == payload.session_id,
                code_suggestions.c.user_id == current_user.id,
                code_suggestions.c.id.in_(payload.suggestion_ids),
            )
            .order_by(code_suggestions.c.id.asc())
        )
        .mappings()
        .all()
    )

    if len(rows) != len(payload.suggestion_ids):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more requested suggestions were not found in this session.",
        )

    # 3. Verify explicit approval status, duplicate paths, and SHA-256 approval integrity.
    base_commit_sha = str(session_row["base_commit_sha"])
    seen_paths: set[str] = set()
    file_records: list[dict[str, Any]] = []

    for row in rows:
        file_path = str(row["file_path"])
        if row["status"] != "approved":
            raise _conflict(
                f"Suggestion for '{file_path}' is '{row['status']}', not 'approved'. "
                "Only explicitly approved suggestions can be prepared.",
                file_path=file_path,
            )

        if file_path.lower() in seen_paths:
            raise _conflict(
                f"Conflicting duplicate file path '{file_path}' in selection.",
                file_path=file_path,
            )
        seen_paths.add(file_path.lower())

        stored_hash = (row["approved_content_sha256"] or "").strip().lower()
        if not stored_hash:
            raise _conflict(
                f"Approval integrity hash is missing for '{file_path}'.",
                file_path=file_path,
            )

        try:
            expected_hash = compute_approval_sha256(
                base_commit_sha=base_commit_sha,
                file_path=file_path,
                original_blob_sha=row["original_blob_sha"],
                proposed_content=row["proposed_content"],
            )
        except ValueError as exc:
            raise _conflict(
                f"Failed to verify approval integrity for '{file_path}': {exc}",
                file_path=file_path,
            ) from exc

        if expected_hash != stored_hash:
            raise _conflict(
                f"Approval integrity SHA-256 mismatch for '{file_path}'. Preparation stopped.",
                file_path=file_path,
            )

        lines_added, lines_removed = count_diff_lines(str(row["unified_diff"] or ""))
        norm_proposed = normalize_line_endings(str(row["proposed_content"]))
        file_records.append(
            {
                "suggestion_id": int(row["id"]),
                "file_path": file_path,
                "change_type": str(row["change_type"]),
                "original_blob_sha": row["original_blob_sha"],
                "approved_content_sha256": stored_hash,
                "original_content": row["original_content"],
                "proposed_content": norm_proposed,
                "unified_diff": str(row["unified_diff"] or ""),
                "lines_added": lines_added,
                "lines_removed": lines_removed,
                "size_bytes": len(norm_proposed.encode("utf-8")),
            }
        )

    # 4. Mandatory remote snapshot verification against immutable commit SHA on GitHub.
    warnings: list[str] = []
    modify_records = [r for r in file_records if r["change_type"] == "modify"]
    create_records = [r for r in file_records if r["change_type"] == "create"]
    try:
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            if modify_records:
                bundle = await fetch_files_for_context(
                    session_row["owner"],
                    session_row["repo"],
                    base_commit_sha,
                    [r["file_path"] for r in modify_records],
                    client=client,
                )
                by_path = {f.path: f for f in bundle.files}
                for rec in modify_records:
                    remote = by_path.get(rec["file_path"])
                    if remote is None:
                        raise _conflict(
                            f"Snapshot stale: '{rec['file_path']}' no longer exists at commit {base_commit_sha[:7]}.",
                            file_path=rec["file_path"],
                        )
                    if remote.blob_sha != rec["original_blob_sha"]:
                        raise _conflict(
                            f"Snapshot stale: original blob SHA for '{rec['file_path']}' does not match the approved snapshot.",
                            file_path=rec["file_path"],
                        )

            if create_records:
                tree = await fetch_repository_tree(
                    session_row["owner"],
                    session_row["repo"],
                    base_commit_sha,
                    client=client,
                )
                if tree.truncated:
                    raise _conflict(
                        "Cannot verify new file paths because the repository tree is truncated at the pinned commit."
                    )
                existing_lower = {e.path.lower() for e in tree.entries}
                for rec in create_records:
                    if rec["file_path"].lower() in existing_lower:
                        raise _conflict(
                            f"Snapshot conflict: '{rec['file_path']}' already exists at commit {base_commit_sha[:7]}.",
                            file_path=rec["file_path"],
                        )
        snapshot_verified = True
    except HTTPException:
        raise
    except GitHubServiceError as exc:
        if exc.status_code in (404, 409):
            raise _conflict(f"Snapshot verification failed: {exc.message}") from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 5. Materialize ephemeral workspace, validate, and always destroy temp dir.
    try:
        with ephemeral_workspace(file_records) as (ws_key, _ws_path):
            workspace_key = ws_key
            checks, validation_warnings = validate_prepared_workspace(
                ws_key,
                file_records,
                run_project_tests=False,
            )
    except ContributionWorkspaceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc

    all_warnings = warnings + validation_warnings
    overall_status = derive_overall_status(checks, all_warnings)
    now = utc_now_iso()

    # 6. Persist DB metadata + durable object-storage artifacts atomically.
    storage = get_object_storage()
    stored_keys: list[str] = []
    try:
        cur = conn.execute(
            insert(contribution_preparations).values(
                user_id=current_user.id,
                session_id=int(session_row["id"]),
                owner=session_row["owner"],
                repo=session_row["repo"],
                issue_number=int(session_row["issue_number"]),
                issue_title=session_row["issue_title"],
                base_ref=session_row["base_ref"],
                base_commit_sha=base_commit_sha,
                workspace_key=workspace_key,
                workspace_status="cleaned",
                overall_status=overall_status,
                approval_verified=1,
                snapshot_verified=1 if snapshot_verified else 0,
                workspace_isolated=1,
                original_repo_preserved=1,
                warnings_json=json.dumps(all_warnings),
                created_at=now,
                updated_at=now,
            )
        )
        prep_id = int(cur.inserted_primary_key[0])

        for rec in file_records:
            f_orig_key: str | None = None
            if rec["original_content"] is not None:
                f_orig_key = build_user_object_key(
                    current_user.id, "contributions", prep_id, f"{rec['file_path']}.orig"
                )
                storage.put(f_orig_key, str(rec["original_content"]).encode("utf-8"), content_type="text/plain; charset=utf-8")
                stored_keys.append(f_orig_key)

            f_prop_key = build_user_object_key(
                current_user.id, "contributions", prep_id, rec["file_path"]
            )
            storage.put(f_prop_key, str(rec["proposed_content"]).encode("utf-8"), content_type="text/plain; charset=utf-8")
            stored_keys.append(f_prop_key)

            f_diff_key = build_user_object_key(
                current_user.id, "contributions", prep_id, f"{rec['file_path']}.diff"
            )
            storage.put(f_diff_key, str(rec["unified_diff"]).encode("utf-8"), content_type="text/x-diff; charset=utf-8")
            stored_keys.append(f_diff_key)

            conn.execute(
                insert(contribution_prepared_files).values(
                    preparation_id=prep_id,
                    suggestion_id=rec["suggestion_id"],
                    user_id=current_user.id,
                    file_path=rec["file_path"],
                    change_type=rec["change_type"],
                    original_blob_sha=rec["original_blob_sha"],
                    approved_content_sha256=rec["approved_content_sha256"],
                    original_content=rec["original_content"],
                    proposed_content=rec["proposed_content"],
                    unified_diff=rec["unified_diff"],
                    original_object_key=f_orig_key,
                    proposed_object_key=f_prop_key,
                    diff_object_key=f_diff_key,
                    lines_added=rec["lines_added"],
                    lines_removed=rec["lines_removed"],
                    size_bytes=rec["size_bytes"],
                    created_at=now,
                )
            )

        for chk in checks:
            conn.execute(
                insert(contribution_validation_checks).values(
                    preparation_id=prep_id,
                    user_id=current_user.id,
                    check_name=chk.check_name,
                    category=chk.category,
                    file_path=chk.file_path,
                    status=chk.status,
                    message=chk.message,
                    duration_ms=chk.duration_ms,
                    executed_at=chk.executed_at,
                )
            )
        conn.commit()
    except (SQLAlchemyError, ObjectStorageError) as exc:
        conn.rollback()
        for k in stored_keys:
            try:
                storage.delete(k)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save contribution preparation.",
        ) from exc
    except Exception:
        conn.rollback()
        for k in stored_keys:
            try:
                storage.delete(k)
            except Exception:
                pass
        raise

    return _load_preparation_detail(conn, prep_id, current_user.id)


@router.get("/sessions", response_model=list[ContributionPreparationSummary])
def list_contribution_preparations(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[ContributionPreparationSummary]:
    """List contribution preparations belonging to the authenticated user."""
    file_count_sq = (
        select(func.count())
        .where(contribution_prepared_files.c.preparation_id == contribution_preparations.c.id)
        .scalar_subquery()
    )
    lines_added_sq = (
        select(func.coalesce(func.sum(contribution_prepared_files.c.lines_added), 0))
        .where(contribution_prepared_files.c.preparation_id == contribution_preparations.c.id)
        .scalar_subquery()
    )
    lines_removed_sq = (
        select(func.coalesce(func.sum(contribution_prepared_files.c.lines_removed), 0))
        .where(contribution_prepared_files.c.preparation_id == contribution_preparations.c.id)
        .scalar_subquery()
    )
    passed_sq = (
        select(func.count())
        .where(
            contribution_validation_checks.c.preparation_id == contribution_preparations.c.id,
            contribution_validation_checks.c.status == "passed",
        )
        .scalar_subquery()
    )
    failed_sq = (
        select(func.count())
        .where(
            contribution_validation_checks.c.preparation_id == contribution_preparations.c.id,
            contribution_validation_checks.c.status == "failed",
        )
        .scalar_subquery()
    )
    skipped_sq = (
        select(func.count())
        .where(
            contribution_validation_checks.c.preparation_id == contribution_preparations.c.id,
            contribution_validation_checks.c.status.in_(["skipped", "unsupported"]),
        )
        .scalar_subquery()
    )

    stmt = (
        select(
            contribution_preparations.c.id,
            contribution_preparations.c.session_id,
            contribution_preparations.c.owner,
            contribution_preparations.c.repo,
            contribution_preparations.c.issue_number,
            contribution_preparations.c.issue_title,
            contribution_preparations.c.base_commit_sha,
            contribution_preparations.c.workspace_status,
            contribution_preparations.c.overall_status,
            contribution_preparations.c.created_at,
            contribution_preparations.c.updated_at,
            file_count_sq.label("file_count"),
            lines_added_sq.label("lines_added"),
            lines_removed_sq.label("lines_removed"),
            passed_sq.label("passed_checks"),
            failed_sq.label("failed_checks"),
            skipped_sq.label("skipped_or_unsupported_checks"),
        )
        .where(contribution_preparations.c.user_id == current_user.id)
        .order_by(
            contribution_preparations.c.created_at.desc(),
            contribution_preparations.c.id.desc(),
        )
    )
    rows = conn.execute(stmt).mappings().all()

    return [
        ContributionPreparationSummary(
            id=int(r["id"]),
            session_id=int(r["session_id"]),
            owner=r["owner"],
            repo=r["repo"],
            repository=f"{r['owner']}/{r['repo']}",
            issue_number=int(r["issue_number"]),
            issue_title=r["issue_title"],
            base_commit_sha=r["base_commit_sha"],
            workspace_status=r["workspace_status"],
            overall_status=r["overall_status"],
            file_count=int(r["file_count"] or 0),
            lines_added=int(r["lines_added"] or 0),
            lines_removed=int(r["lines_removed"] or 0),
            passed_checks=int(r["passed_checks"] or 0),
            failed_checks=int(r["failed_checks"] or 0),
            skipped_or_unsupported_checks=int(r["skipped_or_unsupported_checks"] or 0),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


@router.get("/{preparation_id}", response_model=ContributionPreparationDetail)
def get_contribution_preparation(
    preparation_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> ContributionPreparationDetail:
    """Return full contribution report for one preparation (strictly user-scoped)."""
    return _load_preparation_detail(conn, preparation_id, current_user.id)


@router.get("/{preparation_id}/diff", response_model=ContributionDiffResponse)
def get_contribution_diff(
    preparation_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> ContributionDiffResponse:
    """Return final unified diffs and line stats for one preparation (user-scoped)."""
    detail = _load_preparation_detail(conn, preparation_id, current_user.id)
    return ContributionDiffResponse(
        preparation_id=detail.id,
        repository=detail.repository,
        base_commit_sha=detail.base_commit_sha,
        total_lines_added=detail.total_lines_added,
        total_lines_removed=detail.total_lines_removed,
        files=[
            ContributionDiffFile(
                file_path=f.file_path,
                change_type=f.change_type,
                lines_added=f.lines_added,
                lines_removed=f.lines_removed,
                unified_diff=f.unified_diff,
            )
            for f in detail.files
        ],
    )


@router.post("/{preparation_id}/validate", response_model=ContributionPreparationDetail)
def validate_contribution(
    preparation_id: int,
    payload: ValidateContributionRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> ContributionPreparationDetail:
    """Re-run integrity and safe syntax checks inside an ephemeral cloud workspace."""
    detail = _load_preparation_detail(conn, preparation_id, current_user.id)
    file_records = [
        {
            "file_path": f.file_path,
            "proposed_content": f.proposed_content,
        }
        for f in detail.files
    ]
    try:
        with ephemeral_workspace(file_records) as (ws_key, _ws_path):
            checks, validation_warnings = validate_prepared_workspace(
                ws_key,
                file_records,
                run_project_tests=payload.run_project_tests,
            )
    except ContributionWorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    overall_status = derive_overall_status(checks, validation_warnings)
    now = utc_now_iso()

    try:
        conn.execute(
            delete(contribution_validation_checks).where(
                contribution_validation_checks.c.preparation_id == preparation_id,
                contribution_validation_checks.c.user_id == current_user.id,
            )
        )
        for chk in checks:
            conn.execute(
                insert(contribution_validation_checks).values(
                    preparation_id=preparation_id,
                    user_id=current_user.id,
                    check_name=chk.check_name,
                    category=chk.category,
                    file_path=chk.file_path,
                    status=chk.status,
                    message=chk.message,
                    duration_ms=chk.duration_ms,
                    executed_at=chk.executed_at,
                )
            )
        conn.execute(
            update(contribution_preparations)
            .where(
                contribution_preparations.c.id == preparation_id,
                contribution_preparations.c.user_id == current_user.id,
            )
            .values(
                overall_status=overall_status,
                warnings_json=json.dumps(validation_warnings),
                updated_at=now,
            )
        )
        conn.commit()
    except SQLAlchemyError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist validation results.",
        ) from exc

    return _load_preparation_detail(conn, preparation_id, current_user.id)


@router.delete("/{preparation_id}")
def delete_contribution_preparation(
    preparation_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Safely clean up the isolated workspace and delete the preparation record."""
    row = (
        conn.execute(
            select(contribution_preparations.c.workspace_key).where(
                contribution_preparations.c.id == preparation_id,
                contribution_preparations.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contribution preparation not found.",
        )

    workspace_key = str(row["workspace_key"])
    obj_rows = conn.execute(
        select(
            contribution_prepared_files.c.original_object_key,
            contribution_prepared_files.c.proposed_object_key,
            contribution_prepared_files.c.diff_object_key,
        ).where(
            contribution_prepared_files.c.preparation_id == preparation_id,
            contribution_prepared_files.c.user_id == current_user.id,
        )
    ).all()
    object_keys = [str(k) for r in obj_rows for k in r if k]

    cur = conn.execute(
        delete(contribution_preparations).where(
            contribution_preparations.c.id == preparation_id,
            contribution_preparations.c.user_id == current_user.id,
        )
    )
    conn.commit()

    if cur.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contribution preparation not found.",
        )

    storage = get_object_storage()
    for obj_key in object_keys:
        try:
            storage.delete(obj_key)
        except Exception:
            pass

    cleanup_workspace(workspace_key)
    return {"message": "Contribution preparation and isolated workspace deleted."}
