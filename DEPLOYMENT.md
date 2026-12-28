# FirstPR Cloud Deployment & Recovery Runbook (Single-Origin Render)

> **Status:** Preparation only. No cloud resources have been provisioned or deployed.

## Target Architecture (Zero PC Dependency, Single HTTPS Origin)
- **Single Web Service (`firstpr-api`):** Render Free Docker Web Service built from the multi-stage [`Dockerfile`](Dockerfile):
  - Stage 1 (`node:20-slim`): runs `npm ci && npm run build` inside `frontend/` with no `VITE_API_BASE_URL` (uses relative `/api/*` requests).
  - Stage 2 (`python:3.12-slim`): copies only `frontend/dist` into the runtime image and serves `/` (SPA `index.html`), `/assets/*`, `/api/*`, `/health`, `/ready`, and `/docs`.
- **Database:** Neon PostgreSQL with TLS (`sslmode=require`) & automated backups/PITR.
- **Object Storage:** Private DBByte S3-compatible bucket (`firstpr-storage`, `https://s3.dbbyte.com`, region `auto`, path-style addressing).
- **Email:** Resend HTTPS API (`EMAIL_PROVIDER=resend`) with verified sender domain.
- **GitHub API (Optional Token):** Public repository/issue discovery works unauthenticated (`60 req/hr/IP`). Setting an optional server-side `GITHUB_TOKEN` (fine-grained read-only public token, never exposed to the frontend) raises the limit to `5,000 req/hr`.
- **AI:** Safely disabled by default (`AI_MENTOR_ENABLED=false`). When enabled (`AI_MENTOR_ENABLED=true`), requires server-side `GEMINI_API_KEY` (Google Gemini Interactions API).

## Origin, CORS & Cookie Security
- Because the React frontend and FastAPI backend share **one HTTPS origin** (`https://<your-render-service>.onrender.com`), session cookies stay strict:
  - `HttpOnly=true`
  - `COOKIE_SECURE=true`
  - `COOKIE_SAMESITE=lax`
- Once Render assigns the real service hostname, set these env vars to match it (no trailing slash):
  - `FRONTEND_ORIGINS=https://<your-render-service>.onrender.com`
  - `EMAIL_VERIFY_URL_BASE=https://<your-render-service>.onrender.com/verify-email`
  - `PASSWORD_RESET_URL_BASE=https://<your-render-service>.onrender.com/reset-password`

## Owner-Approved Provisioning & Launch Sequence
1. Ensure Render, Neon, DBByte, Resend, and Google AI Studio accounts are secured under the owner's MFA-protected email.
2. Provision Neon PostgreSQL (TLS `sslmode=require`).
3. Verify private DBByte bucket (`firstpr-storage`, `https://s3.dbbyte.com`, `auto`).
4. Verify sender domain in Resend and create `RESEND_API_KEY`.
5. Create the Render Blueprint from [`render.yaml`](render.yaml) and fill all `sync: false` secrets on `firstpr-api`.
6. Run Alembic migrations once against Neon's direct URL: `alembic upgrade head` (`0001`–`0005`; migrations never run automatically on startup).
7. Run one-time CLI owner bootstrap (`python -m backend.bootstrap_owner`), immediately delete `OWNER_BOOTSTRAP_TOKEN`, verify owner email via `/verify-email`, and enroll TOTP MFA.
8. Verify `/health`, `/ready`, `/api/info`, SPA routes (`/login`, `/forgot-password`, `/reset-password`, `/verify-email`, `/dashboard`), login/session/logout, email delivery, and **PC-OFF acceptance test**.

## Recovery Objectives & Rollback
- **Target RPO:** ≤ 15 minutes (Neon PITR).
- **Target RTO:** ≤ 2 hours.
- **Rollback:** Roll back Render deploy; restore pre-migration Neon branch/PITR snapshot if needed; object storage holds immutable SHA-256-verified artifacts.

## Note on Unused File
- `frontend/vercel.json` is kept intact (not deleted) but is **unused** under single-origin Render hosting.
