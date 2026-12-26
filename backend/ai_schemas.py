from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EvidenceClassification = Literal["verified", "inferred", "suggested"]

EvidenceSource = Literal[
    "github_api:metadata",
    "github_api:languages",
    "github_api:readme",
    "github_api:issue",
    "ai_reasoning",
]

GITHUB_EVIDENCE_SOURCES = {
    "github_api:metadata",
    "github_api:languages",
    "github_api:readme",
    "github_api:issue",
}

# Allowlist of official documentation hostnames (lowercase, exact or subdomain match).
OFFICIAL_DOC_DOMAINS = (
    "docs.python.org",
    "fastapi.tiangolo.com",
    "docs.pydantic.dev",
    "react.dev",
    "vite.dev",
    "vitejs.dev",
    "tailwindcss.com",
    "developer.mozilla.org",
    "typescriptlang.org",
    "www.typescriptlang.org",
    "nodejs.org",
    "docs.github.com",
    "git-scm.com",
    "docs.rs",
    "doc.rust-lang.org",
    "go.dev",
    "pkg.go.dev",
    "flask.palletsprojects.com",
    "docs.djangoproject.com",
    "sqlalchemy.org",
    "docs.sqlalchemy.org",
    "docs.pytest.org",
    "numpy.org",
    "pandas.pydata.org",
    "sqlite.org",
    "www.sqlite.org",
    "kubernetes.io",
    "docs.docker.com",
    "code.visualstudio.com",
)

BLOCKED_HOSTNAMES = {
    "example.com",
    "www.example.com",
    "example.org",
    "example.net",
    "localhost",
    "127.0.0.1",
}


def validate_doc_url(raw_url: str | None) -> tuple[str | None, bool]:
    """Validate an HTTPS documentation URL and classify whether it is official.

    Returns (sanitized_url_or_None, is_official). Never raises on bad model URLs;
    invalid, placeholder, or non-HTTPS URLs are dropped safely.
    """
    if not raw_url or not isinstance(raw_url, str):
        return None, False

    cleaned = raw_url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return None, False
    if "{" in cleaned or "}" in cleaned:
        return None, False

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None, False
    if parsed.username is not None or parsed.password is not None:
        return None, False

    host = (parsed.hostname or "").lower()
    if not host or "." not in host or host in BLOCKED_HOSTNAMES:
        return None, False

    is_official = any(
        host == domain or host.endswith(f".{domain}")
        for domain in OFFICIAL_DOC_DOMAINS
    )
    return cleaned, is_official


# ---------------------------------------------------------------------------
# Request schema (strict: ignores/rejects client-supplied issue title or body)
# ---------------------------------------------------------------------------


class MentorExplainRequest(BaseModel):
    """Authoritative lookup request — client supplies identifiers only."""

    model_config = ConfigDict(extra="forbid")

    owner: str = Field(..., min_length=1, max_length=100)
    repo: str = Field(..., min_length=1, max_length=100)
    issue_number: int = Field(..., ge=1)
    include_repo_context: bool = True

    @field_validator("owner", "repo")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or "/" in cleaned or "\\" in cleaned or any(ch.isspace() for ch in cleaned):
            raise ValueError("Owner and repository names must not contain spaces or slashes.")
        return cleaned


# ---------------------------------------------------------------------------
# Authoritative GitHub data structure (separate from AI interpretation)
# ---------------------------------------------------------------------------


class GitHubIssueSource(BaseModel):
    """Authoritative issue data retrieved directly from GitHub."""

    owner: str
    repo: str
    repository: str
    issue_number: int
    title: str
    state: str
    labels: list[str]
    html_url: str
    updated_at: str
    fetched_at: str


class RepoContextInput(BaseModel):
    """Optional verified repository context passed to the AI provider."""

    description: str | None = None
    default_branch: str | None = None
    languages: dict[str, int] = Field(default_factory=dict)
    readme_excerpt: str | None = None


# ---------------------------------------------------------------------------
# AI Mentor analysis schemas (clearly separated from GitHub data)
# ---------------------------------------------------------------------------


class SimpleExplanation(BaseModel):
    summary: str = Field(..., min_length=1, max_length=600)
    plain_language: str = Field(..., min_length=1, max_length=2000)


class ProblemIdentification(BaseModel):
    what_is_wrong: str = Field(..., min_length=1, max_length=1200)
    why_it_matters: str = Field(..., min_length=1, max_length=1000)
    expected_outcome: str = Field(..., min_length=1, max_length=1000)


class PrerequisitesAndSkills(BaseModel):
    languages: list[str] = Field(default_factory=list, max_length=15)
    frameworks_and_tools: list[str] = Field(default_factory=list, max_length=15)
    concepts_to_learn: list[str] = Field(default_factory=list, max_length=20)


class InvestigationStep(BaseModel):
    step_number: int = Field(..., ge=1, le=20)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=1200)
    classification: EvidenceClassification = "suggested"


class EvidenceClaim(BaseModel):
    claim: str = Field(..., min_length=1, max_length=600)
    classification: EvidenceClassification
    source: EvidenceSource

    @model_validator(mode="after")
    def verify_source_matches_classification(self) -> "EvidenceClaim":
        # Only claims grounded in an actual GitHub API response may be labeled 'verified'.
        if self.classification == "verified" and self.source not in GITHUB_EVIDENCE_SOURCES:
            raise ValueError(
                "Claims marked 'verified' must cite a GitHub API source."
            )
        return self


class RepositoryContextAnalysis(BaseModel):
    context_available: bool
    claims: list[EvidenceClaim] = Field(default_factory=list, max_length=20)
    limitations: str = Field(..., min_length=1, max_length=600)


class LearningResource(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    topic: str = Field(..., min_length=1, max_length=300)
    url: str | None = None
    is_official: bool = False

    @model_validator(mode="after")
    def sanitize_url(self) -> "LearningResource":
        clean_url, official = validate_doc_url(self.url)
        self.url = clean_url
        self.is_official = official
        return self


class MentorAnalysis(BaseModel):
    """AI-generated mentoring guidance (no code generation or fabricated facts)."""

    simple_explanation: SimpleExplanation
    problem_identification: ProblemIdentification
    prerequisites_and_skills: PrerequisitesAndSkills
    investigation_steps: list[InvestigationStep] = Field(default_factory=list, max_length=12)
    repository_context: RepositoryContextAnalysis
    learning_resources: list[LearningResource] = Field(default_factory=list, max_length=10)
    uncertainty_note: str = Field(..., min_length=1, max_length=800)


class MentorExplainResponse(BaseModel):
    """Top-level response keeping authoritative GitHub data separate from AI output."""

    github_source: GitHubIssueSource
    mentor_analysis: MentorAnalysis
    provider: str
    model: str
    generated_at: str
    cached: bool = False


class MentorStatusResponse(BaseModel):
    configured: bool
    provider: str | None
    model: str | None
    require_auth: bool = True
