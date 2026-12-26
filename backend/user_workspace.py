import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, insert, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from backend.auth import UserPublic, get_current_user
from backend.database import bookmarked_issues, get_db, saved_repositories

router = APIRouter(prefix="/api/user", tags=["Personal Workspace"])


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_github_url(url: str) -> str:
    cleaned = url.strip()
    if not cleaned.startswith(("https://github.com/", "http://github.com/")):
        raise ValueError("URL must be a valid GitHub link starting with https://github.com/.")
    return cleaned


class SaveRepositoryRequest(BaseModel):
    owner: str = Field(..., min_length=1, max_length=100)
    repo: str = Field(..., min_length=1, max_length=100)
    html_url: str = Field(..., min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("owner", "repo")
    @classmethod
    def clean_slug(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or "/" in cleaned or " " in cleaned:
            raise ValueError("Owner and repository names must not contain spaces or slashes.")
        return cleaned

    @field_validator("html_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return _validate_github_url(value)

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned[:500] if cleaned else None


class SavedRepositoryResponse(BaseModel):
    id: int
    owner: str
    repo: str
    html_url: str
    description: str | None
    created_at: str


class BookmarkIssueRequest(BaseModel):
    owner: str = Field(..., min_length=1, max_length=100)
    repo: str = Field(..., min_length=1, max_length=100)
    issue_number: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=300)
    html_url: str = Field(..., min_length=1, max_length=400)
    description_preview: str | None = Field(default=None, max_length=400)
    labels: list[str] = Field(default_factory=list, max_length=25)

    @field_validator("owner", "repo")
    @classmethod
    def clean_slug(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or "/" in cleaned or " " in cleaned:
            raise ValueError("Owner and repository names must not contain spaces or slashes.")
        return cleaned

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Issue title cannot be empty.")
        return cleaned

    @field_validator("html_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return _validate_github_url(value)

    @field_validator("description_preview")
    @classmethod
    def clean_preview(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned[:400] if cleaned else None

    @field_validator("labels")
    @classmethod
    def clean_labels(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for label in values:
            item = str(label).strip()[:60]
            if item and item.lower() not in seen:
                seen.add(item.lower())
                cleaned.append(item)
        return cleaned


class BookmarkedIssueResponse(BaseModel):
    id: int
    owner: str
    repo: str
    issue_number: int
    title: str
    html_url: str
    description_preview: str | None
    labels: list[str]
    created_at: str


class DeleteMessage(BaseModel):
    message: str


def _row_to_saved_repo(row: Any) -> SavedRepositoryResponse:
    return SavedRepositoryResponse(
        id=int(row["id"]),
        owner=row["owner"],
        repo=row["repo"],
        html_url=row["html_url"] or "",
        description=row["description"],
        created_at=row["created_at"],
    )


def _row_to_bookmark(row: Any) -> BookmarkedIssueResponse:
    raw_labels = row["labels_json"] or "[]"
    try:
        labels = json.loads(raw_labels)
        if not isinstance(labels, list):
            labels = []
    except json.JSONDecodeError:
        labels = []

    return BookmarkedIssueResponse(
        id=int(row["id"]),
        owner=row["owner"],
        repo=row["repo"],
        issue_number=int(row["issue_number"]),
        title=row["title"] or "",
        html_url=row["html_url"] or "",
        description_preview=row["description_preview"],
        labels=[str(lbl) for lbl in labels],
        created_at=row["created_at"],
    )


# ---------------------------------------------------------------------------
# Saved Repositories
# ---------------------------------------------------------------------------


@router.post(
    "/saved-repositories",
    response_model=SavedRepositoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def save_repository(
    payload: SaveRepositoryRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> SavedRepositoryResponse:
    """Save a public GitHub repository to the authenticated user's workspace."""
    created_at = _utc_now_iso()
    try:
        result = conn.execute(
            insert(saved_repositories).values(
                user_id=current_user.id,
                owner=payload.owner,
                repo=payload.repo,
                html_url=payload.html_url,
                description=payload.description,
                created_at=created_at,
            )
        )
        conn.commit()
    except IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository '{payload.owner}/{payload.repo}' is already saved.",
        ) from exc

    return SavedRepositoryResponse(
        id=int(result.inserted_primary_key[0]),
        owner=payload.owner,
        repo=payload.repo,
        html_url=payload.html_url,
        description=payload.description,
        created_at=created_at,
    )


@router.get("/saved-repositories", response_model=list[SavedRepositoryResponse])
def list_saved_repositories(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[SavedRepositoryResponse]:
    """Return all repositories saved by the authenticated user (newest first)."""
    stmt = (
        select(
            saved_repositories.c.id,
            saved_repositories.c.owner,
            saved_repositories.c.repo,
            saved_repositories.c.html_url,
            saved_repositories.c.description,
            saved_repositories.c.created_at,
        )
        .where(saved_repositories.c.user_id == current_user.id)
        .order_by(saved_repositories.c.created_at.desc(), saved_repositories.c.id.desc())
    )
    rows = conn.execute(stmt).mappings().all()
    return [_row_to_saved_repo(row) for row in rows]


@router.delete("/saved-repositories/{repository_id}", response_model=DeleteMessage)
def delete_saved_repository(
    repository_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> DeleteMessage:
    """Remove a saved repository belonging to the authenticated user."""
    result = conn.execute(
        delete(saved_repositories).where(
            saved_repositories.c.id == repository_id,
            saved_repositories.c.user_id == current_user.id,
        )
    )
    conn.commit()

    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved repository not found.",
        )

    return DeleteMessage(message="Repository removed from saved list.")


# ---------------------------------------------------------------------------
# Bookmarked Issues
# ---------------------------------------------------------------------------


@router.post(
    "/bookmarked-issues",
    response_model=BookmarkedIssueResponse,
    status_code=status.HTTP_201_CREATED,
)
def bookmark_issue(
    payload: BookmarkIssueRequest,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> BookmarkedIssueResponse:
    """Bookmark an open GitHub issue in the authenticated user's workspace."""
    created_at = _utc_now_iso()
    labels_json = json.dumps(payload.labels)

    try:
        result = conn.execute(
            insert(bookmarked_issues).values(
                user_id=current_user.id,
                owner=payload.owner,
                repo=payload.repo,
                issue_number=payload.issue_number,
                title=payload.title,
                html_url=payload.html_url,
                description_preview=payload.description_preview,
                labels_json=labels_json,
                created_at=created_at,
            )
        )
        conn.commit()
    except IntegrityError as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Issue #{payload.issue_number} in '{payload.owner}/{payload.repo}' is already bookmarked.",
        ) from exc

    return BookmarkedIssueResponse(
        id=int(result.inserted_primary_key[0]),
        owner=payload.owner,
        repo=payload.repo,
        issue_number=payload.issue_number,
        title=payload.title,
        html_url=payload.html_url,
        description_preview=payload.description_preview,
        labels=payload.labels,
        created_at=created_at,
    )


@router.get("/bookmarked-issues", response_model=list[BookmarkedIssueResponse])
def list_bookmarked_issues(
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> list[BookmarkedIssueResponse]:
    """Return all issues bookmarked by the authenticated user (newest first)."""
    stmt = (
        select(
            bookmarked_issues.c.id,
            bookmarked_issues.c.owner,
            bookmarked_issues.c.repo,
            bookmarked_issues.c.issue_number,
            bookmarked_issues.c.title,
            bookmarked_issues.c.html_url,
            bookmarked_issues.c.description_preview,
            bookmarked_issues.c.labels_json,
            bookmarked_issues.c.created_at,
        )
        .where(bookmarked_issues.c.user_id == current_user.id)
        .order_by(bookmarked_issues.c.created_at.desc(), bookmarked_issues.c.id.desc())
    )
    rows = conn.execute(stmt).mappings().all()
    return [_row_to_bookmark(row) for row in rows]


@router.delete("/bookmarked-issues/{bookmark_id}", response_model=DeleteMessage)
def delete_bookmarked_issue(
    bookmark_id: int,
    current_user: UserPublic = Depends(get_current_user),
    conn: Connection = Depends(get_db),
) -> DeleteMessage:
    """Remove a bookmarked issue belonging to the authenticated user."""
    result = conn.execute(
        delete(bookmarked_issues).where(
            bookmarked_issues.c.id == bookmark_id,
            bookmarked_issues.c.user_id == current_user.id,
        )
    )
    conn.commit()

    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bookmarked issue not found.",
        )

    return DeleteMessage(message="Issue removed from bookmarks.")
