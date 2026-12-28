"""FastAPI router for Phase 7 AI Code Suggestions with Human Approval.

All endpoints unconditionally require authentication via `Depends(get_current_user)`.
All database queries are parameterized and strictly scoped to `current_user.id`.
Approvals record conceptual human decisions in SQLite and NEVER modify files,
create commits, or open pull requests.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, delete, func, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from backend.ai_router import PerUserRateLimiter
from backend.ai_service import (
    MAX_README_EXCERPT_CHARS,
    AIMentorError,
    AIMentorRateLimitError,
    AIMentorUnavailableError,
)
from backend.auth import UserPublic, get_current_user
from backend.code_suggestion_service import (
    get_code_suggestion_provider,
    validate_and_build_diffs,
)
from backend.config import (
    AI_MENTOR_ENABLED,
    AI_SUGGESTION_RATE_LIMIT_PER_HOUR,
    AI_SUGGESTION_RATE_LIMIT_PER_MIN,
    APP_ENV,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)
from backend.database import (
    code_suggestions,
    contribution_preparations,
    contribution_prepared_files,
    get_db,
    suggestion_sessions,
)
from backend.contribution_service import cleanup_workspace
from backend.rate_limit_service import SharedDBRateLimiter
from backend.storage_service import (
    ObjectStorageError,
    build_user_object_key,
    get_object_storage,
)
from backend.github_service import (
    REQUEST_TIMEOUT,
    GitHubRateLimitError,
    GitHubServiceError,
    fetch_repository_languages,
    fetch_repository_metadata,
    fetch_repository_readme,
    get_github_headers,
)
from backend.issue_finder import fetch_issue_by_number
from backend.repo_content_service import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_PER_SESSION,
    MAX_TOTAL_CONTEXT_BYTES,
    RepoTreeResult,
    fetch_files_for_context,
    fetch_repository_tree,
    resolve_commit_sha,
    validate_repo_slug,
)
from backend.suggestion_schemas import (
    CodeSuggestionItem,
    GenerateSuggestionsRequest,
    GitHubIssueRef,
    SuggestionDecisionRequest,
    SuggestionDecisionResponse,
    SuggestionSessionResponse,
    SuggestionSessionSummary,
    SuggestionStatusResponse,
    compute_approval_sha256,
)

router = APIRouter(prefix="/api/suggestions", tags=["Code Suggestions"])

_suggestion_rate_limiter: PerUserRateLimiter | SharedDBRateLimiter = (
    SharedDBRateLimiter(
        scope="suggestions",
        per_minute=AI_SUGGESTION_RATE_LIMIT_PER_MIN,
        per_hour=AI_SUGGESTION_RATE_LIMIT_PER_HOUR,
    )
    if APP_ENV in {"staging", "production"}
    else PerUserRateLimiter(
        per_minute=AI_SUGGESTION_RATE_LIMIT_PER_MIN,
        per_hour=AI_SUGGESTION_RATE_LIMIT_PER_HOUR,
    )
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except json.JSONDecodeError:
        pass
    return []


def _row_to_suggestion_item(row: Any, base_commit_sha: str) -> CodeSuggestionItem:
    return CodeSuggestionItem(
        id=int(row["id"]),
        session_id=int(row["session_id"]),
        file_path=row["file_path"],
        change_type=row["change_type"],
        base_commit_sha=base_commit_sha,
        original_blob_sha=row["original_blob_sha"],
        original_content=row["original_content"],
        proposed_content=row["proposed_content"],
        unified_diff=row["unified_diff"],
        explanation=row["explanation"],
        rationale=row["rationale"],
        risks=_parse_json_list(row["risks_json"]),
        test_guidance=_parse_json_list(row["test_guidance_json"]),
        status=row["status"],
        decision_note=row["decision_note"],
        decided_at=row["decided_at"],
        approved_content_sha256=row["approved_content_sha256"],
        created_at=row["created_at"],
    )


@router.get("/status", response_model=SuggestionStatusResponse)
def suggestion_status(
    _current_user: UserPublic = Depends(get_current_user),
) -> SuggestionStatusResponse:
    """Report whether the AI code suggestion provider is configured (no secrets)."""
    configured = bool(AI_MENTOR_ENABLED and GEMINI_API_KEY and GEMINI_MODEL)
    return SuggestionStatusResponse(
        configured=configured,
        provider="gemini" if configured else None,
        model=GEMINI_MODEL if configured else None,
        require_auth=True,
        max_files=MAX_FILES_PER_SESSION,
        max_file_bytes=MAX_FILE_SIZE_BYTES,
        max_total_context_bytes=MAX_TOTAL_CONTEXT_BYTES,
    )


@router.get("/repo-tree/{owner}/{repo}", response_model=RepoTreeResult)
async def get_repo_tree(
    owner: str,
    repo: str,
    ref: str | None = Query(
        default=None,
        max_length=200,
        description="Optional branch, tag, or commit SHA (defaults to repository default branch).",
    ),
    path: str | None = Query(
        default=None,
        max_length=500,
        description="Optional directory prefix to filter tree entries.",
    ),
    _current_user: UserPublic = Depends(get_current_user),
) -> RepoTreeResult:
    """Retrieve a read-only repository tree pinned to an immutable commit SHA."""
    try:
        clean_owner, clean_repo = validate_repo_slug(owner, repo)
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            target_ref = ref
            if not target_ref:
                metadata = await fetch_repository_metadata(client, clean_owner, clean_repo)
                target_ref = str(metadata.get("default_branch") or "main")

            commit_sha = await resolve_commit_sha(
                clean_owner, clean_repo, target_ref, client=client
            )
            return await fetch_repository_tree(
                clean_owner,
                clean_repo,
                commit_sha,
                directory_prefix=path,
                client=client,
            )
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post(
    "/generate",
    response_model=SuggestionSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_suggestions(
    payload: GenerateSuggestionsRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> SuggestionSessionResponse:
    """Fetch authoritative GitHub issue & files, generate proposals, compute diffs, and persist."""
    try:
        provider = get_code_suggestion_provider()
    except AIMentorUnavailableError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 1. Enforce per-user rate limit BEFORE any GitHub API fetches so rejected
    #    requests consume zero GitHub quota.
    try:
        _suggestion_rate_limiter.check_and_record(current_user.id)
    except AIMentorRateLimitError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 2. Fetch authoritative issue (rejects pull requests).
    try:
        issue = await fetch_issue_by_number(
            owner=payload.owner,
            repo=payload.repo,
            issue_number=payload.issue_number,
        )
    except GitHubRateLimitError as exc:
        headers = (
            {"X-RateLimit-Reset": str(exc.reset_at)}
            if exc.reset_at is not None
            else None
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 3. Fetch repo metadata, resolve immutable commit SHA, and fetch selected files.
    try:
        async with httpx.AsyncClient(
            headers=get_github_headers(),
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            metadata = await fetch_repository_metadata(client, payload.owner, payload.repo)
            base_ref = str(metadata.get("default_branch") or "main")
            base_commit_sha = await resolve_commit_sha(
                payload.owner, payload.repo, base_ref, client=client
            )
            bundle = await fetch_files_for_context(
                payload.owner,
                payload.repo,
                base_commit_sha,
                payload.file_paths,
                client=client,
            )

            # Fetch full tree at pinned commit SHA to guard create proposals against collisions.
            repo_tree: RepoTreeResult | None = None
            try:
                repo_tree = await fetch_repository_tree(
                    payload.owner,
                    payload.repo,
                    base_commit_sha,
                    client=client,
                )
            except GitHubServiceError:
                repo_tree = None

            # Optional supplementary context (soft-fails cleanly)
            languages: dict[str, int] = {}
            readme_excerpt: str | None = None
            try:
                languages = await fetch_repository_languages(
                    client, payload.owner, payload.repo
                )
            except GitHubServiceError:
                languages = {}

            if payload.include_readme:
                try:
                    readme_raw = await fetch_repository_readme(
                        client, payload.owner, payload.repo
                    )
                    if isinstance(readme_raw, str) and readme_raw.strip():
                        readme_excerpt = readme_raw[:MAX_README_EXCERPT_CHARS]
                except GitHubServiceError:
                    readme_excerpt = None
    except GitHubRateLimitError as exc:
        headers = (
            {"X-RateLimit-Reset": str(exc.reset_at)}
            if exc.reset_at is not None
            else None
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message, headers=headers
        ) from exc
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 4. Call the configured AI suggestion provider (zero PII or user credentials sent).
    try:
        ai_payload = await provider.generate_suggestions(
            issue=issue,
            files=bundle.files,
            repo_description=metadata.get("description"),
            languages=languages,
            readme_excerpt=readme_excerpt,
        )
        validated_proposals = validate_and_build_diffs(
            ai_payload,
            bundle.files,
            repo_tree=repo_tree,
        )
    except AIMentorError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 5. Persist session and individual suggestions inside an explicit transaction.
    created_at = _utc_now_iso()
    issue_title = str(issue.get("title") or "")
    issue_updated_at = str(issue.get("updated_at") or "")

    storage = get_object_storage()
    stored_keys: list[str] = []
    try:
        cur = conn.execute(
            insert(suggestion_sessions).values(
                user_id=current_user.id,
                owner=payload.owner,
                repo=payload.repo,
                issue_number=payload.issue_number,
                issue_title=issue_title,
                issue_updated_at=issue_updated_at,
                base_ref=base_ref,
                base_commit_sha=base_commit_sha,
                overall_summary=ai_payload.overall_summary,
                limitations=ai_payload.limitations,
                provider=provider.name,
                model=provider.model,
                created_at=created_at,
            )
        )
        session_id = int(cur.inserted_primary_key[0])

        items: list[CodeSuggestionItem] = []
        for prop in validated_proposals:
            risks_json = json.dumps(prop.risks)
            guidance_json = json.dumps(prop.test_guidance)
            s_cur = conn.execute(
                insert(code_suggestions).values(
                    session_id=session_id,
                    user_id=current_user.id,
                    file_path=prop.file_path,
                    change_type=prop.change_type,
                    original_blob_sha=prop.original_blob_sha,
                    original_content=prop.original_content,
                    proposed_content=prop.proposed_content,
                    unified_diff=prop.unified_diff,
                    explanation=prop.explanation,
                    rationale=prop.rationale,
                    risks_json=risks_json,
                    test_guidance_json=guidance_json,
                    status="pending",
                    created_at=created_at,
                )
            )
            sug_id = int(s_cur.inserted_primary_key[0])

            # Persist durable snapshots, proposed content, and diff in object storage.
            orig_key: str | None = None
            if prop.original_content is not None:
                orig_bytes = prop.original_content.encode("utf-8")
                orig_key = build_user_object_key(
                    current_user.id, "suggestions", sug_id, "original.txt"
                )
                storage.put(orig_key, orig_bytes, content_type="text/plain; charset=utf-8")
                stored_keys.append(orig_key)

            prop_bytes = prop.proposed_content.encode("utf-8")
            prop_key = build_user_object_key(
                current_user.id, "suggestions", sug_id, "proposed.txt"
            )
            storage.put(prop_key, prop_bytes, content_type="text/plain; charset=utf-8")
            stored_keys.append(prop_key)

            diff_bytes = prop.unified_diff.encode("utf-8")
            diff_key = build_user_object_key(
                current_user.id, "suggestions", sug_id, "patch.diff"
            )
            storage.put(diff_key, diff_bytes, content_type="text/x-diff; charset=utf-8")
            stored_keys.append(diff_key)

            conn.execute(
                update(code_suggestions)
                .where(code_suggestions.c.id == sug_id)
                .values(
                    original_object_key=orig_key,
                    proposed_object_key=prop_key,
                    diff_object_key=diff_key,
                )
            )

            items.append(
                CodeSuggestionItem(
                    id=sug_id,
                    session_id=session_id,
                    file_path=prop.file_path,
                    change_type=prop.change_type,  # type: ignore[arg-type]
                    base_commit_sha=base_commit_sha,
                    original_blob_sha=prop.original_blob_sha,
                    original_content=prop.original_content,
                    proposed_content=prop.proposed_content,
                    unified_diff=prop.unified_diff,
                    explanation=prop.explanation,
                    rationale=prop.rationale,
                    risks=prop.risks,
                    test_guidance=prop.test_guidance,
                    status="pending",
                    created_at=created_at,
                )
            )
        conn.commit()
    except (SQLAlchemyError, ObjectStorageError) as exc:
        conn.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save suggestion session.",
        ) from exc
    except Exception:
        conn.rollback()
        for key in stored_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise

    return SuggestionSessionResponse(
        id=session_id,
        github_source=GitHubIssueRef(
            owner=payload.owner,
            repo=payload.repo,
            repository=f"{payload.owner}/{payload.repo}",
            issue_number=payload.issue_number,
            issue_title=issue_title,
            issue_updated_at=issue_updated_at,
            base_ref=base_ref,
            base_commit_sha=base_commit_sha,
            fetched_at=created_at,
        ),
        overall_summary=ai_payload.overall_summary,
        limitations=ai_payload.limitations,
        provider=provider.name,
        model=provider.model,
        created_at=created_at,
        suggestions=items,
    )


@router.get("/sessions", response_model=list[SuggestionSessionSummary])
def list_suggestion_sessions(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[SuggestionSessionSummary]:
    """List suggestion sessions belonging to the authenticated user (newest first)."""
    stmt = (
        select(
            suggestion_sessions.c.id,
            suggestion_sessions.c.owner,
            suggestion_sessions.c.repo,
            suggestion_sessions.c.issue_number,
            suggestion_sessions.c.issue_title,
            suggestion_sessions.c.base_commit_sha,
            suggestion_sessions.c.overall_summary,
            suggestion_sessions.c.provider,
            suggestion_sessions.c.model,
            suggestion_sessions.c.created_at,
            func.sum(case((code_suggestions.c.status == "pending", 1), else_=0)).label("pending_count"),
            func.sum(case((code_suggestions.c.status == "approved", 1), else_=0)).label("approved_count"),
            func.sum(case((code_suggestions.c.status == "rejected", 1), else_=0)).label("rejected_count"),
        )
        .select_from(
            suggestion_sessions.outerjoin(
                code_suggestions,
                code_suggestions.c.session_id == suggestion_sessions.c.id,
            )
        )
        .where(suggestion_sessions.c.user_id == current_user.id)
        .group_by(suggestion_sessions.c.id)
        .order_by(suggestion_sessions.c.created_at.desc(), suggestion_sessions.c.id.desc())
    )
    rows = conn.execute(stmt).mappings().all()

    return [
        SuggestionSessionSummary(
            id=int(row["id"]),
            owner=row["owner"],
            repo=row["repo"],
            issue_number=int(row["issue_number"]),
            issue_title=row["issue_title"],
            base_commit_sha=row["base_commit_sha"],
            overall_summary=row["overall_summary"],
            provider=row["provider"],
            model=row["model"],
            created_at=row["created_at"],
            pending_count=int(row["pending_count"] or 0),
            approved_count=int(row["approved_count"] or 0),
            rejected_count=int(row["rejected_count"] or 0),
        )
        for row in rows
    ]


@router.get("/sessions/{session_id}", response_model=SuggestionSessionResponse)
def get_suggestion_session(
    session_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> SuggestionSessionResponse:
    """Return one suggestion session and its suggestions (strictly user-scoped)."""
    session_row = (
        conn.execute(
            select(
                suggestion_sessions.c.id,
                suggestion_sessions.c.user_id,
                suggestion_sessions.c.owner,
                suggestion_sessions.c.repo,
                suggestion_sessions.c.issue_number,
                suggestion_sessions.c.issue_title,
                suggestion_sessions.c.issue_updated_at,
                suggestion_sessions.c.base_ref,
                suggestion_sessions.c.base_commit_sha,
                suggestion_sessions.c.overall_summary,
                suggestion_sessions.c.limitations,
                suggestion_sessions.c.provider,
                suggestion_sessions.c.model,
                suggestion_sessions.c.created_at,
            ).where(
                suggestion_sessions.c.id == session_id,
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

    suggestion_rows = (
        conn.execute(
            select(
                code_suggestions.c.id,
                code_suggestions.c.session_id,
                code_suggestions.c.file_path,
                code_suggestions.c.change_type,
                code_suggestions.c.original_blob_sha,
                code_suggestions.c.original_content,
                code_suggestions.c.proposed_content,
                code_suggestions.c.unified_diff,
                code_suggestions.c.explanation,
                code_suggestions.c.rationale,
                code_suggestions.c.risks_json,
                code_suggestions.c.test_guidance_json,
                code_suggestions.c.status,
                code_suggestions.c.decision_note,
                code_suggestions.c.decided_at,
                code_suggestions.c.approved_content_sha256,
                code_suggestions.c.created_at,
            )
            .where(
                code_suggestions.c.session_id == session_id,
                code_suggestions.c.user_id == current_user.id,
            )
            .order_by(code_suggestions.c.id.asc())
        )
        .mappings()
        .all()
    )

    base_sha = session_row["base_commit_sha"]
    return SuggestionSessionResponse(
        id=int(session_row["id"]),
        github_source=GitHubIssueRef(
            owner=session_row["owner"],
            repo=session_row["repo"],
            repository=f"{session_row['owner']}/{session_row['repo']}",
            issue_number=int(session_row["issue_number"]),
            issue_title=session_row["issue_title"],
            issue_updated_at=session_row["issue_updated_at"],
            base_ref=session_row["base_ref"],
            base_commit_sha=base_sha,
            fetched_at=session_row["created_at"],
        ),
        overall_summary=session_row["overall_summary"],
        limitations=session_row["limitations"],
        provider=session_row["provider"],
        model=session_row["model"],
        created_at=session_row["created_at"],
        suggestions=[_row_to_suggestion_item(r, base_sha) for r in suggestion_rows],
    )


@router.post("/{suggestion_id}/decision", response_model=SuggestionDecisionResponse)
def decide_suggestion(
    suggestion_id: int,
    payload: SuggestionDecisionRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> SuggestionDecisionResponse:
    """Record explicit human approval or rejection for a pending code suggestion.

    Approval records a conceptual decision + integrity hash only; it never
    modifies repository files, creates commits, or opens pull requests.
    """
    row = (
        conn.execute(
            select(
                code_suggestions.c.id,
                code_suggestions.c.session_id,
                code_suggestions.c.file_path,
                code_suggestions.c.change_type,
                code_suggestions.c.original_blob_sha,
                code_suggestions.c.proposed_content,
                code_suggestions.c.status,
                suggestion_sessions.c.base_commit_sha,
            )
            .select_from(
                code_suggestions.join(
                    suggestion_sessions,
                    suggestion_sessions.c.id == code_suggestions.c.session_id,
                )
            )
            .where(
                code_suggestions.c.id == suggestion_id,
                code_suggestions.c.user_id == current_user.id,
                suggestion_sessions.c.user_id == current_user.id,
            )
        )
        .mappings()
        .first()
    )

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Code suggestion not found.",
        )

    if row["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This suggestion has already been {row['status']}.",
        )

    if (
        payload.confirm_base_commit_sha is not None
        and payload.confirm_base_commit_sha != row["base_commit_sha"]
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Base commit SHA mismatch. Please reload the session before deciding.",
        )

    approved_sha256: str | None = None
    if payload.decision == "approved":
        # Both base commit SHA and original blob SHA (for modify) are mandatory for approval.
        if not payload.confirm_base_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Base commit SHA confirmation is required to approve this suggestion. Please reload the session and try again.",
            )
        if row["change_type"] == "modify":
            if not row["original_blob_sha"]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Original file blob SHA is missing; cannot verify snapshot integrity.",
                )
            if not payload.confirm_original_blob_sha:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Original file blob SHA confirmation is required to approve this suggestion. Please reload the session and try again.",
                )
            if payload.confirm_original_blob_sha != row["original_blob_sha"]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Original file blob SHA mismatch. Please reload the session before approving.",
                )
        elif payload.confirm_original_blob_sha is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Unexpected original blob SHA confirmation for a new file creation proposal.",
            )

        approved_sha256 = compute_approval_sha256(
            base_commit_sha=row["base_commit_sha"],
            file_path=row["file_path"],
            original_blob_sha=row["original_blob_sha"],
            proposed_content=row["proposed_content"],
        )

    decided_at = _utc_now_iso()
    cur = conn.execute(
        update(code_suggestions)
        .where(
            code_suggestions.c.id == suggestion_id,
            code_suggestions.c.user_id == current_user.id,
            code_suggestions.c.status == "pending",
        )
        .values(
            status=payload.decision,
            decision_note=payload.decision_note,
            decided_at=decided_at,
            approved_content_sha256=approved_sha256,
        )
    )
    conn.commit()

    if cur.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Suggestion status changed concurrently; please reload.",
        )

    return SuggestionDecisionResponse(
        id=suggestion_id,
        session_id=int(row["session_id"]),
        status=payload.decision,
        decision_note=payload.decision_note,
        decided_at=decided_at,
        approved_content_sha256=approved_sha256,
        message=(
            "Suggestion approved conceptually. No repository files or commits were modified."
            if payload.decision == "approved"
            else "Suggestion rejected."
        ),
    )


@router.delete("/sessions/{session_id}")
def delete_suggestion_session(
    session_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> dict[str, str]:
    """Delete a suggestion session owned by the authenticated user and clean up workspaces."""
    ws_rows = conn.execute(
        select(
            contribution_preparations.c.id,
            contribution_preparations.c.workspace_key,
        ).where(
            contribution_preparations.c.session_id == session_id,
            contribution_preparations.c.user_id == current_user.id,
        )
    ).all()
    prep_ids = [int(r[0]) for r in ws_rows]
    ws_keys = [str(r[1]) for r in ws_rows if r[1]]

    obj_rows = conn.execute(
        select(
            code_suggestions.c.original_object_key,
            code_suggestions.c.proposed_object_key,
            code_suggestions.c.diff_object_key,
        ).where(
            code_suggestions.c.session_id == session_id,
            code_suggestions.c.user_id == current_user.id,
        )
    ).all()
    candidate_keys: set[str] = {str(k) for row in obj_rows for k in row if k}

    if prep_ids:
        prep_obj_rows = conn.execute(
            select(
                contribution_prepared_files.c.original_object_key,
                contribution_prepared_files.c.proposed_object_key,
                contribution_prepared_files.c.diff_object_key,
            ).where(
                contribution_prepared_files.c.preparation_id.in_(prep_ids),
                contribution_prepared_files.c.user_id == current_user.id,
            )
        ).all()
        candidate_keys.update(str(k) for row in prep_obj_rows for k in row if k)

    cur = conn.execute(
        delete(suggestion_sessions).where(
            suggestion_sessions.c.id == session_id,
            suggestion_sessions.c.user_id == current_user.id,
        )
    )
    conn.commit()

    if cur.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Suggestion session not found.",
        )

    # Delete only objects scoped to this user that have zero remaining DB references.
    storage = get_object_storage()
    user_prefix = f"users/{current_user.id}/"
    for obj_key in sorted(candidate_keys):
        if not obj_key.startswith(user_prefix):
            continue
        still_in_suggestions = conn.execute(
            select(func.count()).where(
                (code_suggestions.c.original_object_key == obj_key)
                | (code_suggestions.c.proposed_object_key == obj_key)
                | (code_suggestions.c.diff_object_key == obj_key)
            )
        ).scalar_one()
        still_in_preps = conn.execute(
            select(func.count()).where(
                (contribution_prepared_files.c.original_object_key == obj_key)
                | (contribution_prepared_files.c.proposed_object_key == obj_key)
                | (contribution_prepared_files.c.diff_object_key == obj_key)
            )
        ).scalar_one()
        if int(still_in_suggestions) == 0 and int(still_in_preps) == 0:
            try:
                storage.delete(obj_key)
            except Exception:
                pass

    for key in ws_keys:
        try:
            cleanup_workspace(key)
        except OSError:
            pass

    return {"message": "Suggestion session deleted."}
