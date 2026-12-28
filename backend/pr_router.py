"""FastAPI router for Pull Request Preparation & Review (SQLAlchemy 2 Core).

Creates tamper-evident PR preparation packages from verified contribution
preparations. Never creates Git commits, pushes branches, or opens GitHub PRs.
All endpoints unconditionally require authentication and strict user scoping.
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from backend.auth import UserPublic, get_current_user
from backend.contribution_service import (
    ContributionWorkspaceError,
    ephemeral_workspace,
    utc_now_iso,
)
from backend.storage_service import (
    ObjectStorageError,
    get_object_storage,
    validate_object_key_for_user,
)
from backend.database import (
    contribution_preparations,
    contribution_prepared_files,
    contribution_validation_checks,
    get_db,
    pr_preparations,
)
from backend.github_service import (
    REQUEST_TIMEOUT,
    GitHubServiceError,
    get_github_headers,
)
from backend.pr_schemas import (
    CreatePRPreparationRequest,
    EligiblePreparationSummary,
    PRFileSummary,
    PRIntegrityChecklist,
    PRPreparationDecisionRequest,
    PRPreparationDetail,
    PRPreparationSummary,
    UpdatePRPreparationRequest,
)
from backend.pr_service import (
    compute_package_sha256,
    generate_branch_name,
    generate_pr_body,
    generate_pr_title,
)
from backend.repo_content_service import (
    fetch_files_for_context,
    fetch_repository_tree,
    resolve_commit_sha,
)
from backend.suggestion_schemas import (
    compute_approval_sha256,
    normalize_line_endings,
)

router = APIRouter(prefix="/api/pr-preparations", tags=["Pull Request Preparations"])

_ELIGIBLE_PARENT_STATUSES = ("prepared", "prepared_with_warnings")


def _conflict(message: str, file_path: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"message": message}
    if file_path:
        detail["file_path"] = file_path
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _fetch_parent_files(
    conn: Connection,
    preparation_id: int,
    user_id: int,
) -> list[dict[str, Any]]:
    rows = (
        conn.execute(
            select(contribution_prepared_files)
            .where(
                contribution_prepared_files.c.preparation_id == preparation_id,
                contribution_prepared_files.c.user_id == user_id,
            )
            .order_by(contribution_prepared_files.c.file_path.asc())
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def _verify_workspace_files(
    workspace_key: str,
    base_commit_sha: str,
    files: list[dict[str, Any]],
    *,
    user_id: int | None = None,
) -> tuple[bool, str | None]:
    """Verify durable content hashes via an ephemeral workspace (no persistent disk dependency)."""
    if not files:
        return False, "No prepared files found."

    storage = get_object_storage()
    hydrated: list[dict[str, Any]] = []

    for f in files:
        file_path = str(f["file_path"])
        proposed_text: str | None = None
        obj_key = f.get("proposed_object_key")
        if obj_key and user_id is not None:
            try:
                safe_key = validate_object_key_for_user(str(obj_key), user_id)
                if storage.exists(safe_key):
                    proposed_text = storage.get(safe_key).decode("utf-8")
            except (ObjectStorageError, UnicodeDecodeError) as exc:
                return False, f"Object storage verification failed for '{file_path}': {exc}"

        if proposed_text is None:
            proposed_text = normalize_line_endings(str(f["proposed_content"]))

        try:
            recomputed_approval = compute_approval_sha256(
                base_commit_sha=base_commit_sha,
                file_path=file_path,
                original_blob_sha=f.get("original_blob_sha"),
                proposed_content=proposed_text,
            )
        except ValueError:
            return False, f"Approval integrity check failed for '{file_path}'."

        stored_approval = str(f.get("approved_content_sha256") or "").strip().lower()
        if not stored_approval or recomputed_approval != stored_approval:
            return False, f"Approval integrity SHA-256 mismatch for '{file_path}'."

        hydrated.append({"file_path": file_path, "proposed_content": proposed_text})

    # Reconstruct inside an ephemeral temp directory and verify on-disk bytes, then clean up.
    try:
        with ephemeral_workspace(hydrated) as (_ws_key, ws_dir):
            for rec in hydrated:
                target_path = ws_dir.joinpath(*rec["file_path"].split("/"))
                actual_bytes = target_path.read_bytes()
                expected_bytes = normalize_line_endings(rec["proposed_content"]).encode("utf-8")
                if hashlib.sha256(actual_bytes).hexdigest() != hashlib.sha256(expected_bytes).hexdigest():
                    return False, f"Workspace file '{rec['file_path']}' does not match its approved content digest."
    except ContributionWorkspaceError as exc:
        return False, exc.message

    return True, None


def _load_pr_detail(
    conn: Connection,
    pr_id: int,
    user_id: int,
) -> PRPreparationDetail:
    stmt = (
        select(
            pr_preparations.c.id,
            pr_preparations.c.preparation_id,
            pr_preparations.c.owner,
            pr_preparations.c.repo,
            pr_preparations.c.issue_number,
            pr_preparations.c.base_ref,
            pr_preparations.c.base_commit_sha,
            pr_preparations.c.proposed_branch_name,
            pr_preparations.c.pr_title,
            pr_preparations.c.pr_body,
            pr_preparations.c.package_sha256,
            pr_preparations.c.status,
            pr_preparations.c.approval_note,
            pr_preparations.c.approved_at,
            pr_preparations.c.created_at,
            pr_preparations.c.updated_at,
            contribution_preparations.c.issue_title,
            contribution_preparations.c.overall_status.label("parent_status"),
            contribution_preparations.c.approval_verified,
            contribution_preparations.c.snapshot_verified,
            contribution_preparations.c.workspace_isolated,
            contribution_preparations.c.workspace_key,
        )
        .select_from(
            pr_preparations.join(
                contribution_preparations,
                contribution_preparations.c.id == pr_preparations.c.preparation_id,
            )
        )
        .where(
            pr_preparations.c.id == pr_id,
            pr_preparations.c.user_id == user_id,
            contribution_preparations.c.user_id == user_id,
        )
    )
    row = conn.execute(stmt).mappings().first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pull request preparation not found.",
        )

    file_rows = _fetch_parent_files(conn, int(row["preparation_id"]), user_id)
    ws_ok, _ = _verify_workspace_files(
        str(row["workspace_key"]),
        str(row["base_commit_sha"]),
        file_rows,
        user_id=user_id,
    )
    expected_pkg_sha = compute_package_sha256(
        preparation_id=int(row["preparation_id"]),
        owner=row["owner"],
        repo=row["repo"],
        issue_number=int(row["issue_number"]),
        base_ref=row["base_ref"],
        base_commit_sha=row["base_commit_sha"],
        proposed_branch_name=row["proposed_branch_name"],
        pr_title=row["pr_title"],
        pr_body=row["pr_body"],
        files=file_rows,
    )
    pkg_hash_valid = expected_pkg_sha == str(row["package_sha256"]).strip().lower()

    files = [
        PRFileSummary(
            file_path=f["file_path"],
            change_type=f["change_type"],
            original_blob_sha=f["original_blob_sha"],
            approved_content_sha256=f["approved_content_sha256"],
            original_content=f["original_content"],
            proposed_content=f["proposed_content"],
            unified_diff=f["unified_diff"],
            lines_added=int(f["lines_added"]),
            lines_removed=int(f["lines_removed"]),
            size_bytes=int(f["size_bytes"]),
        )
        for f in file_rows
    ]

    return PRPreparationDetail(
        id=int(row["id"]),
        preparation_id=int(row["preparation_id"]),
        owner=row["owner"],
        repo=row["repo"],
        repository=f"{row['owner']}/{row['repo']}",
        issue_number=int(row["issue_number"]),
        issue_title=row["issue_title"],
        base_ref=row["base_ref"],
        base_commit_sha=row["base_commit_sha"],
        proposed_branch_name=row["proposed_branch_name"],
        pr_title=row["pr_title"],
        pr_body=row["pr_body"],
        package_sha256=row["package_sha256"],
        status=row["status"],
        approval_note=row["approval_note"],
        approved_at=row["approved_at"],
        integrity=PRIntegrityChecklist(
            parent_status_eligible=row["parent_status"] in _ELIGIBLE_PARENT_STATUSES,
            approval_verified=bool(row["approval_verified"]),
            snapshot_verified=bool(row["snapshot_verified"]),
            workspace_isolated=bool(row["workspace_isolated"]),
            workspace_files_verified=ws_ok,
            package_hash_valid=pkg_hash_valid,
            github_writes_performed=False,
        ),
        files=files,
        total_lines_added=sum(f.lines_added for f in files),
        total_lines_removed=sum(f.lines_removed for f in files),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("/eligible", response_model=list[EligiblePreparationSummary])
def list_eligible_preparations(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[EligiblePreparationSummary]:
    """List verified contribution preparations eligible for PR package creation."""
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

    stmt = (
        select(
            contribution_preparations.c.id,
            contribution_preparations.c.owner,
            contribution_preparations.c.repo,
            contribution_preparations.c.issue_number,
            contribution_preparations.c.issue_title,
            contribution_preparations.c.base_ref,
            contribution_preparations.c.base_commit_sha,
            contribution_preparations.c.overall_status,
            contribution_preparations.c.created_at,
            file_count_sq.label("file_count"),
            lines_added_sq.label("lines_added"),
            lines_removed_sq.label("lines_removed"),
        )
        .where(
            contribution_preparations.c.user_id == current_user.id,
            contribution_preparations.c.overall_status.in_(list(_ELIGIBLE_PARENT_STATUSES)),
            contribution_preparations.c.approval_verified == 1,
            contribution_preparations.c.snapshot_verified == 1,
            contribution_preparations.c.workspace_isolated == 1,
            contribution_preparations.c.workspace_status.in_(["active", "cleaned"]),
        )
        .order_by(
            contribution_preparations.c.created_at.desc(),
            contribution_preparations.c.id.desc(),
        )
    )
    rows = conn.execute(stmt).mappings().all()

    return [
        EligiblePreparationSummary(
            id=int(r["id"]),
            owner=r["owner"],
            repo=r["repo"],
            repository=f"{r['owner']}/{r['repo']}",
            issue_number=int(r["issue_number"]),
            issue_title=r["issue_title"],
            base_ref=r["base_ref"],
            base_commit_sha=r["base_commit_sha"],
            overall_status=r["overall_status"],
            file_count=int(r["file_count"] or 0),
            lines_added=int(r["lines_added"] or 0),
            lines_removed=int(r["lines_removed"] or 0),
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.post(
    "/",
    response_model=PRPreparationDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_pr_preparation(
    payload: CreatePRPreparationRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> PRPreparationDetail:
    """Re-verify parent contribution, workspace, and remote snapshot; create draft PR package."""
    # 1. Verify parent contribution ownership.
    parent = (
        conn.execute(
            select(contribution_preparations).where(
                contribution_preparations.c.id == payload.preparation_id,
                contribution_preparations.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )
    if parent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contribution preparation not found.",
        )

    # 2–5. Verify parent status and recorded integrity flags.
    if parent["overall_status"] not in _ELIGIBLE_PARENT_STATUSES:
        raise _conflict(
            f"Contribution preparation status is '{parent['overall_status']}'. "
            "Only 'prepared' or 'prepared_with_warnings' contributions are eligible."
        )
    if not parent["approval_verified"]:
        raise _conflict("Parent contribution approval integrity is not verified.")
    if not parent["snapshot_verified"]:
        raise _conflict("Parent contribution remote snapshot integrity is not verified.")
    if not parent["workspace_isolated"] or parent["workspace_status"] not in ("active", "cleaned"):
        raise _conflict("Parent contribution workspace is not isolated.")

    file_records = _fetch_parent_files(conn, int(parent["id"]), current_user.id)
    if not file_records:
        raise _conflict("Parent contribution contains no prepared files.")

    base_commit_sha = str(parent["base_commit_sha"]).strip().lower()

    # 6–8. Verify managed workspace isolation, symlink/path safety, and file SHA-256 digests.
    ws_ok, ws_err = _verify_workspace_files(
        str(parent["workspace_key"]),
        base_commit_sha,
        file_records,
        user_id=current_user.id,
    )
    if not ws_ok:
        raise _conflict(ws_err or "Workspace verification failed.")

    # 9–11. Mandatory remote verification against GitHub (never bypassable).
    modify_records = [r for r in file_records if r["change_type"] == "modify"]
    create_records = [r for r in file_records if r["change_type"] == "create"]
    try:
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            resolved_sha = await resolve_commit_sha(
                parent["owner"],
                parent["repo"],
                base_commit_sha,
                client=client,
            )
            if resolved_sha != base_commit_sha:
                raise _conflict(
                    f"Original commit SHA mismatch: expected {base_commit_sha[:7]}, got {resolved_sha[:7]}."
                )

            if modify_records:
                bundle = await fetch_files_for_context(
                    parent["owner"],
                    parent["repo"],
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
                            f"Snapshot stale: original blob SHA for '{rec['file_path']}' does not match.",
                            file_path=rec["file_path"],
                        )

            if create_records:
                tree = await fetch_repository_tree(
                    parent["owner"],
                    parent["repo"],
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
    except HTTPException:
        raise
    except GitHubServiceError as exc:
        if exc.status_code in (404, 409):
            raise _conflict(f"Remote snapshot verification failed: {exc.message}") from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # Load actual recorded validation checks for grounded PR description.
    check_rows = (
        conn.execute(
            select(
                contribution_validation_checks.c.check_name,
                contribution_validation_checks.c.file_path,
                contribution_validation_checks.c.status,
                contribution_validation_checks.c.message,
            )
            .where(
                contribution_validation_checks.c.preparation_id == int(parent["id"]),
                contribution_validation_checks.c.user_id == current_user.id,
            )
            .order_by(contribution_validation_checks.c.id.asc())
        )
        .mappings()
        .all()
    )
    validation_checks = [dict(r) for r in check_rows]

    branch_name = payload.proposed_branch_name or generate_branch_name(
        int(parent["issue_number"]), str(parent["issue_title"])
    )
    pr_title = payload.pr_title or generate_pr_title(
        int(parent["issue_number"]), str(parent["issue_title"])
    )
    pr_body = payload.pr_body or generate_pr_body(
        owner=parent["owner"],
        repo=parent["repo"],
        issue_number=int(parent["issue_number"]),
        issue_title=str(parent["issue_title"]),
        base_ref=str(parent["base_ref"]),
        base_commit_sha=base_commit_sha,
        files=file_records,
        validation_checks=validation_checks,
    )

    package_sha256 = compute_package_sha256(
        preparation_id=int(parent["id"]),
        owner=parent["owner"],
        repo=parent["repo"],
        issue_number=int(parent["issue_number"]),
        base_ref=str(parent["base_ref"]),
        base_commit_sha=base_commit_sha,
        proposed_branch_name=branch_name,
        pr_title=pr_title,
        pr_body=pr_body,
        files=file_records,
    )
    now = utc_now_iso()

    try:
        cur = conn.execute(
            insert(pr_preparations).values(
                user_id=current_user.id,
                preparation_id=int(parent["id"]),
                owner=parent["owner"],
                repo=parent["repo"],
                issue_number=int(parent["issue_number"]),
                base_ref=str(parent["base_ref"]),
                base_commit_sha=base_commit_sha,
                proposed_branch_name=branch_name,
                pr_title=pr_title,
                pr_body=pr_body,
                package_sha256=package_sha256,
                status="draft",
                created_at=now,
                updated_at=now,
            )
        )
        pr_id = int(cur.inserted_primary_key[0])
        conn.commit()
    except SQLAlchemyError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save pull request preparation package.",
        ) from exc
    except Exception:
        conn.rollback()
        raise

    return _load_pr_detail(conn, pr_id, current_user.id)


@router.get("/", response_model=list[PRPreparationSummary])
def list_pr_preparations(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[PRPreparationSummary]:
    """List PR preparation packages belonging to the authenticated user."""
    file_count_sq = (
        select(func.count())
        .where(contribution_prepared_files.c.preparation_id == pr_preparations.c.preparation_id)
        .scalar_subquery()
    )
    lines_added_sq = (
        select(func.coalesce(func.sum(contribution_prepared_files.c.lines_added), 0))
        .where(contribution_prepared_files.c.preparation_id == pr_preparations.c.preparation_id)
        .scalar_subquery()
    )
    lines_removed_sq = (
        select(func.coalesce(func.sum(contribution_prepared_files.c.lines_removed), 0))
        .where(contribution_prepared_files.c.preparation_id == pr_preparations.c.preparation_id)
        .scalar_subquery()
    )

    stmt = (
        select(
            pr_preparations.c.id,
            pr_preparations.c.preparation_id,
            pr_preparations.c.owner,
            pr_preparations.c.repo,
            pr_preparations.c.issue_number,
            pr_preparations.c.base_ref,
            pr_preparations.c.base_commit_sha,
            pr_preparations.c.proposed_branch_name,
            pr_preparations.c.pr_title,
            pr_preparations.c.package_sha256,
            pr_preparations.c.status,
            pr_preparations.c.created_at,
            pr_preparations.c.updated_at,
            file_count_sq.label("file_count"),
            lines_added_sq.label("lines_added"),
            lines_removed_sq.label("lines_removed"),
        )
        .where(pr_preparations.c.user_id == current_user.id)
        .order_by(pr_preparations.c.created_at.desc(), pr_preparations.c.id.desc())
    )
    rows = conn.execute(stmt).mappings().all()

    return [
        PRPreparationSummary(
            id=int(r["id"]),
            preparation_id=int(r["preparation_id"]),
            owner=r["owner"],
            repo=r["repo"],
            repository=f"{r['owner']}/{r['repo']}",
            issue_number=int(r["issue_number"]),
            base_ref=r["base_ref"],
            base_commit_sha=r["base_commit_sha"],
            proposed_branch_name=r["proposed_branch_name"],
            pr_title=r["pr_title"],
            package_sha256=r["package_sha256"],
            status=r["status"],
            file_count=int(r["file_count"] or 0),
            lines_added=int(r["lines_added"] or 0),
            lines_removed=int(r["lines_removed"] or 0),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


@router.get("/{pr_id}", response_model=PRPreparationDetail)
def get_pr_preparation(
    pr_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> PRPreparationDetail:
    """Return one PR preparation package (strictly user-scoped)."""
    return _load_pr_detail(conn, pr_id, current_user.id)


@router.patch("/{pr_id}", response_model=PRPreparationDetail)
def update_pr_preparation(
    pr_id: int,
    payload: UpdatePRPreparationRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> PRPreparationDetail:
    """Edit branch name, title, or body while status is 'draft'; recomputes package SHA-256."""
    row = (
        conn.execute(
            select(pr_preparations).where(
                pr_preparations.c.id == pr_id,
                pr_preparations.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pull request preparation not found.",
        )
    if row["status"] != "draft":
        raise _conflict(
            f"Cannot edit a PR package with status '{row['status']}'. Only 'draft' packages can be edited."
        )

    new_branch = payload.proposed_branch_name or str(row["proposed_branch_name"])
    new_title = payload.pr_title or str(row["pr_title"])
    new_body = payload.pr_body or str(row["pr_body"])

    file_records = _fetch_parent_files(conn, int(row["preparation_id"]), current_user.id)
    new_hash = compute_package_sha256(
        preparation_id=int(row["preparation_id"]),
        owner=row["owner"],
        repo=row["repo"],
        issue_number=int(row["issue_number"]),
        base_ref=str(row["base_ref"]),
        base_commit_sha=str(row["base_commit_sha"]),
        proposed_branch_name=new_branch,
        pr_title=new_title,
        pr_body=new_body,
        files=file_records,
    )
    now = utc_now_iso()

    conn.execute(
        update(pr_preparations)
        .where(
            pr_preparations.c.id == pr_id,
            pr_preparations.c.user_id == current_user.id,
            pr_preparations.c.status == "draft",
        )
        .values(
            proposed_branch_name=new_branch,
            pr_title=new_title,
            pr_body=new_body,
            package_sha256=new_hash,
            updated_at=now,
        )
    )
    conn.commit()
    return _load_pr_detail(conn, pr_id, current_user.id)


@router.post("/{pr_id}/decision", response_model=PRPreparationDetail)
def decide_pr_preparation(
    pr_id: int,
    payload: PRPreparationDecisionRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> PRPreparationDetail:
    """Record explicit approval or rejection bound to confirm_package_sha256."""
    row = (
        conn.execute(
            select(pr_preparations).where(
                pr_preparations.c.id == pr_id,
                pr_preparations.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pull request preparation not found.",
        )
    if row["status"] != "draft":
        raise _conflict(
            f"This PR package has already been finalized as '{row['status']}'."
        )

    file_records = _fetch_parent_files(conn, int(row["preparation_id"]), current_user.id)
    expected_hash = compute_package_sha256(
        preparation_id=int(row["preparation_id"]),
        owner=row["owner"],
        repo=row["repo"],
        issue_number=int(row["issue_number"]),
        base_ref=str(row["base_ref"]),
        base_commit_sha=str(row["base_commit_sha"]),
        proposed_branch_name=str(row["proposed_branch_name"]),
        pr_title=str(row["pr_title"]),
        pr_body=str(row["pr_body"]),
        files=file_records,
    )
    stored_hash = str(row["package_sha256"]).strip().lower()
    if expected_hash != stored_hash:
        raise _conflict(
            "PR package integrity hash mismatch. The package appears altered; decision blocked."
        )
    if payload.confirm_package_sha256 != expected_hash:
        raise _conflict(
            "Package hash confirmation mismatch. Please reload the package before deciding."
        )

    now = utc_now_iso()
    cur = conn.execute(
        update(pr_preparations)
        .where(
            pr_preparations.c.id == pr_id,
            pr_preparations.c.user_id == current_user.id,
            pr_preparations.c.status == "draft",
        )
        .values(
            status=payload.decision,
            approval_note=payload.approval_note,
            approved_at=now,
            updated_at=now,
        )
    )
    conn.commit()
    if cur.rowcount == 0:
        raise _conflict("PR package status changed concurrently; please reload.")

    return _load_pr_detail(conn, pr_id, current_user.id)


@router.delete("/{pr_id}")
def delete_pr_preparation(
    pr_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Delete a PR preparation package owned by the authenticated user."""
    cur = conn.execute(
        delete(pr_preparations).where(
            pr_preparations.c.id == pr_id,
            pr_preparations.c.user_id == current_user.id,
        )
    )
    conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pull request preparation not found.",
        )
    return {"message": "Pull request preparation deleted."}
