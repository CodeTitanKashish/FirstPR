# FirstPR

**Your first step into open source.**  
Built by team **APEX_HAYES**.

FirstPR is an AI-assisted open-source contribution assistant designed for beginners who want to understand real GitHub issues, inspect relevant repository files, review proposed code changes, and prepare clean contribution packages — while keeping a human in explicit control of every decision.

---

## Problem Being Solved

Absolute beginners often struggle with their first open-source contribution because they have to navigate unfamiliar repositories, decipher jargon-heavy issue threads, identify which files matter, and understand how to propose safe, reviewable changes without accidentally breaking code or guessing maintainer expectations.

FirstPR breaks that journey into guided, transparent, approval-gated steps.

---

## Target Users

- First-time open-source contributors and students
- Hackathon participants learning real-world GitHub workflows
- Junior developers exploring unfamiliar public repositories

---

## Implemented & Verified Features

- **Public GitHub Repository Explorer** (`/explore`) — Inspect repository metadata, stars, forks, open issue counts, default branch, languages, and README via the public GitHub REST API (with rate-limit header visibility and short-TTL caching).
- **Beginner-Friendly Issue Discovery** (`/issues`) — Browse open issues (excluding pull requests), filter by label, and toggle `good first issue` filtering.
- **Authentication & Account Security** (`/signup`, `/login`, `/forgot-password`, `/reset-password`) — Registration (with optional invite-only beta gate), Argon2id password hashing, HMAC-hashed `HttpOnly` cookie sessions, neutral anti-enumeration forgot-password flow, single-use expiring password-reset tokens with session revocation, and sole-owner authority (CLI bootstrap, RFC 6238 TOTP MFA, single-use recovery codes, email verification tokens, immutable audit logs).
- **Personal Workspace** (`/saved`, `/bookmarks`) — Save repositories and bookmark issues per authenticated user.
- **AI Issue Mentor** — Explains a fetched GitHub issue in beginner-friendly language across six sections (simple explanation, problem identification, prerequisites, investigation steps, repository context, learning resources) using Gemini with `store: false`, evidence classifications (`verified` / `inferred` / `suggested`), and official documentation URL validation. Authoritative GitHub facts are kept separate from AI interpretation.
- **AI Code Suggestions with Human Approval** (`/suggestions`) — Fetches pinned commit-SHA repository content (up to 3 files, 100 KB/file, 250 KB total), enforces `modify`/`create` only (blocks `delete`), renders unified diffs, validates against snapshot tampering, and requires explicit human approval or rejection.
- **Contribution Preparation & Validation** (`/contributions`) — Re-verifies approved snapshots against the remote repository, stages changes in an isolated ephemeral workspace (`0o700`, cleaned on exit), runs safe syntax/integrity checks (`ast.parse`, `json.loads`, `node --check`), and persists durable preparation records.
- **Pull Request Preparation & Review** (`/pull-requests`) — Generates deterministic SHA-256-hashed PR preparation packages (branch name, title, description, copy controls, draft editing, approval/rejection). **Never creates GitHub commits, branches, pushes, or pull requests automatically.**

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React, Vite, Tailwind CSS, React Router, Lucide React |
| **Backend** | Python, FastAPI, Pydantic, httpx, Argon2id (`argon2-cffi`) |
| **Database & Migrations** | SQLAlchemy 2 Core, Alembic (`0001`–`0005`), PostgreSQL (staging/production), disposable in-memory SQLite (local dev/tests) |
| **Object Storage** | Private Cloudflare R2 (`S3ObjectStorage` / `boto3` in staging/production), `InMemoryObjectStorage` (dev/tests) |
| **AI Provider** | Google Gemini Interactions API (`gemini-3.6-flash`, stateless `store: false`) |
| **Email Provider** | Resend HTTPS API (`EMAIL_PROVIDER=resend` in staging/production), `NoOpEmailProvider` (dev/tests) |
| **CI & Deployment Config** | GitHub Actions (`.github/workflows/ci.yml`), `Dockerfile`, `render.yaml` |

---

## Local Installation & Startup

### Prerequisites
- Python 3.12+ (virtual environment recommended)
- Node.js 20+ and npm
- Git

### 1. Backend Setup

```powershell
# Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Copy environment template and configure SECRET_KEY (and optional GEMINI_API_KEY)
Copy-Item .env.example .env

# Start the FastAPI server
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Local backend endpoints:
- API root: `http://127.0.0.1:8000/`
- Health (liveness): `http://127.0.0.1:8000/health`
- Readiness (DB check): `http://127.0.0.1:8000/ready`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### 2. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Local frontend URL: `http://localhost:5173/`  
During local development, Vite proxies `/api` and `/health` requests to `http://127.0.0.1:8000` (see `frontend/vite.config.js`).

### 3. Running Tests & Production Build

```powershell
# Backend test suite (uses disposable in-memory SQLite)
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"

# Frontend production build
cd frontend
npm run build
```

---

## Environment Configuration

Copy [`.env.example`](.env.example) to `.env` and fill in values locally. **Never commit `.env` or any real secrets.**

- **Development defaults:** Leaving `DATABASE_URL` empty in `APP_ENV=development` or `test` uses disposable in-memory SQLite so no persistent user database is silently created on disk. Leaving `EMAIL_PROVIDER=noop` disables outbound email delivery in dev/test.
- **Staging & production fail-fast guards:** When `APP_ENV` is `staging` or `production`, `validate_production_config()` requires:
  - PostgreSQL `DATABASE_URL` with TLS (`sslmode=require`, `verify-full`, or `verify-ca`) — SQLite is strictly prohibited.
  - `COOKIE_SECURE=true` and HTTPS non-localhost `FRONTEND_ORIGINS`.
  - Complete private Cloudflare R2 credentials (`R2_BUCKET`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`).
  - `GEMINI_API_KEY`.
  - `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM`, and HTTPS non-localhost `EMAIL_VERIFY_URL_BASE`.

For deployment architecture and owner bootstrap steps, see [`DEPLOYMENT.md`](DEPLOYMENT.md) and [`BETA_CHECKLIST.md`](BETA_CHECKLIST.md).

---

## Security & Human-Approval Principles

- **Mandatory human control:** AI generates suggestions and preparation packages only; users must explicitly approve or reject every proposed change.
- **No autonomous GitHub writes:** FirstPR never automatically creates branches, commits, pushes, or pull requests.
- **Exclusive owner authority:** Sole-owner account creation is CLI-only (`backend/bootstrap_owner.py`) and protected by a partial unique index (`idx_single_owner`), email verification, TOTP MFA, and append-only audit logs. Public signup always creates standard `user` accounts.
- **Zero secret leakage:** Tokens and passwords are never stored in plaintext (Argon2id for passwords; HMAC-SHA256 for sessions and reset tokens). Sensitive paths (`.env`, private keys, credentials) are blocked in repository content fetching.
- **Zero PC dependency in production:** Staging/production architectures rely exclusively on managed cloud services (PostgreSQL, R2, Resend, Render, Cloudflare Pages).

---

## Current Limitations & Deployment Status

- **Deployment status:** **Not yet deployed publicly.** Cloud infrastructure (managed PostgreSQL, Cloudflare R2, Resend, Render backend, Cloudflare Pages frontend) has not been provisioned; this repository contains source code, tests, CI, and deployment blueprints only.
- **Email delivery:** Live Resend email delivery has not yet been verified against a real domain/API key (automated tests use mocked providers).
- **Database migrations:** Alembic migrations `0001`–`0005` have been tested on disposable SQLite; verification against live PostgreSQL 16 is pending staging provisioning.
- **GitHub API rate limit:** Public repository discovery uses unauthenticated GitHub REST API calls (`60 req/hr` per IP), mitigated by short-TTL caching and cooldown handling.
- **Password-reset rate limiter:** Currently uses in-memory per-process buckets; pair with a shared DB or edge rate limiter for multi-instance deployments.
- **Live browser QA:** Interactive Chrome DevTools verification of `/contributions`, `/pull-requests`, `/forgot-password`, and `/reset-password` has not yet been run via automation.

---

## License

This project is licensed under the [MIT License](LICENSE) — Copyright (c) 2026 APEX_HAYES.
