from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import text

from backend.ai_router import router as mentor_router
from backend.auth import router as auth_router
from backend.config import APP_ENV, FRONTEND_ORIGINS, validate_production_config
from backend.database import get_engine, init_db
from backend.github_service import GitHubServiceError, get_repository_details
from backend.issue_finder import (
    DEFAULT_PER_PAGE,
    MAX_PER_PAGE,
    find_repository_issues,
)
from backend.contribution_router import router as contribution_router
from backend.owner_router import router as owner_router
from backend.pr_router import router as pr_router
from backend.storage_service import init_object_storage
from backend.suggestion_router import router as suggestion_router
from backend.user_workspace import router as workspace_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Validate staging/production config, initialize storage, and init dev SQLite schema."""
    if APP_ENV in {"staging", "production"}:
        validate_production_config()
    init_object_storage(app_env=APP_ENV)
    init_db()
    yield


# Create the main FastAPI application instance.
# FastAPI uses these details for the automatic documentation pages (/docs).
app = FastAPI(
    title="FirstPR API",
    description="Backend API for FirstPR by team APEX_HAYES.",
    version="0.2.0",
    lifespan=lifespan,
)

# Enable CORS with credentials for configured frontend origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
)

# Register authentication (/api/auth/*), personal workspace (/api/user/*),
# AI mentor (/api/mentor/*), and code suggestions (/api/suggestions/*) routes.
app.include_router(auth_router)
app.include_router(workspace_router)
app.include_router(mentor_router)
app.include_router(suggestion_router)
app.include_router(contribution_router)
app.include_router(pr_router)
app.include_router(owner_router)


class RepositoryDetails(BaseModel):
    """Structured response schema for a public GitHub repository."""

    name: str
    owner: str
    description: str | None
    html_url: str
    stars: int
    forks: int
    open_issues_count: int
    default_branch: str
    languages: dict[str, int]
    readme: str | None


class GitHubIssue(BaseModel):
    """Structured response schema for a single open GitHub issue."""

    number: int
    title: str
    body: str | None
    labels: list[str]
    html_url: str
    created_at: str
    updated_at: str
    comments: int


class IssueListResponse(BaseModel):
    """Response wrapper containing open issues and applied filters."""

    repository: str
    applied_labels: list[str]
    count: int
    issues: list[GitHubIssue]


@app.get("/api/info", response_model=dict[str, str])
def read_api_info() -> dict[str, str]:
    """Return a welcome message with project and team information."""
    return {
        "project": "FirstPR",
        "team": "APEX_HAYES",
        "message": "Welcome to FirstPR!",
    }


@app.get("/health", response_model=dict[str, str])
def health_check() -> dict[str, str]:
    """Return a simple status payload confirming the server is running."""
    return {
        "status": "healthy",
    }


@app.get("/ready", response_model=dict[str, str])
def readiness_check(response: Response) -> dict[str, str]:
    """Check database connectivity without exposing credentials or internals."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not_ready", "database": "unavailable"}


@app.get("/api/repositories/{owner}/{repo}", response_model=RepositoryDetails)
async def explore_repository(owner: str, repo: str) -> RepositoryDetails:
    """Fetch public repository metadata, languages, and README from GitHub."""
    try:
        details = await get_repository_details(owner, repo)
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return RepositoryDetails(**details)


@app.get(
    "/api/repositories/{owner}/{repo}/issues",
    response_model=IssueListResponse,
)
async def list_repository_issues(
    owner: str,
    repo: str,
    label: str | None = Query(
        default=None,
        description="Optional label (or comma-separated labels) to filter open issues.",
    ),
    per_page: int = Query(
        default=DEFAULT_PER_PAGE,
        ge=1,
        le=MAX_PER_PAGE,
        description=f"Maximum number of issues to return (1–{MAX_PER_PAGE}).",
    ),
    beginner_friendly: bool = Query(
        default=False,
        description="When true, filters for issues labelled 'good first issue'.",
    ),
) -> IssueListResponse:
    """Fetch open issues (excluding pull requests) for a public GitHub repository."""
    try:
        result = await find_repository_issues(
            owner=owner,
            repo=repo,
            label=label,
            per_page=per_page,
            beginner_friendly=beginner_friendly,
        )
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return IssueListResponse(**result)


# ---------------------------------------------------------------------------
# Single-origin compiled React SPA serving (registered AFTER all API routes)
# ---------------------------------------------------------------------------
FRONTEND_DIST_DIR = (Path(__file__).resolve().parent.parent / "frontend" / "dist").resolve()
_FRONTEND_ASSETS_DIR = FRONTEND_DIST_DIR / "assets"
if _FRONTEND_ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_ASSETS_DIR)), name="frontend-assets")


def _serve_spa_index() -> Response:
    index_path = FRONTEND_DIST_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Frontend build not found.",
        )
    return FileResponse(index_path, media_type="text/html")


@app.get("/", include_in_schema=False)
def serve_root() -> Response:
    """Serve the compiled React application root (or API info if dist is absent)."""
    if (FRONTEND_DIST_DIR / "index.html").is_file():
        return _serve_spa_index()
    return Response(
        content='{"project":"FirstPR","team":"APEX_HAYES","message":"Welcome to FirstPR!"}',
        media_type="application/json",
    )


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_fallback(full_path: str) -> Response:
    """Serve safe static files from frontend/dist or fall back to index.html for SPA routes.

    Unknown /api/* paths always return JSON 404 (never HTML). Path traversal is strictly blocked.
    """
    normalized = (full_path or "").replace("\\", "/").lstrip("/")
    if normalized == "api" or normalized.startswith("api/"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API endpoint not found.",
        )

    if "\x00" in normalized or ".." in normalized.split("/"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")

    if normalized and FRONTEND_DIST_DIR.is_dir():
        candidate = (FRONTEND_DIST_DIR / normalized).resolve()
        if candidate.is_relative_to(FRONTEND_DIST_DIR) and candidate.is_file():
            return FileResponse(candidate)

    return _serve_spa_index()
