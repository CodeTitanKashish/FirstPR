# FirstPR Cloud Deployment & Recovery Runbook (Render-Only Hosting)

> **Status:** Preparation only. No cloud resources have been provisioned or deployed.

## Target Architecture (Zero PC Dependency)
- **Frontend:** Render Static Site (`firstpr-web`) — builds with `cd frontend && npm ci && npm run build`, publishes `frontend/dist`, SPA rewrite `/*` → `/index.html`.
- **Backend:** Render Docker Web Service (`firstpr-api`) — builds root [`Dockerfile`](Dockerfile), binds Render's dynamic `${PORT:-8000}`, health check at `/ready`.
- **Database:** Neon PostgreSQL with TLS (`sslmode=require`) & automated backups/PITR.
- **Object Storage:** Private Cloudflare R2 bucket with object versioning (zero public ACLs).
- **Email:** Resend HTTPS API (`EMAIL_PROVIDER=resend`) with verified sender domain.
- **AI:** Google Gemini Interactions API (`GEMINI_API_KEY`, server-side only).

## Frontend-to-Backend API URL, CORS & Cookies
- **Frontend (`firstpr-web`):** Set `VITE_API_BASE_URL` to the exact HTTPS URL of `firstpr-api` (no trailing slash), e.g. `https://api.<domain>` or `https://firstpr-api.onrender.com`.
- **Backend (`firstpr-api`):** Set `FRONTEND_ORIGINS` to the exact HTTPS URL of `firstpr-web` (no trailing slash, no wildcards, no localhost).
- **Cookie Security:**
  - Always keep `COOKIE_SECURE=true` and `HttpOnly` enabled (enforced in `staging` and `production`).
  - **Recommended (Same-Site Custom Domain):** Map `app.<domain>` → `firstpr-web` and `api.<domain>` → `firstpr-api`. Both share the same registrable domain, so keep `COOKIE_SAMESITE=lax`.
  - **Default `*.onrender.com` Hostnames:** Because `onrender.com` is on the Public Suffix List, `firstpr-web.onrender.com` and `firstpr-api.onrender.com` are cross-site in browsers. To send session cookies across them, you must either use custom subdomains (recommended) or explicitly set `COOKIE_SAMESITE=none` alongside `COOKIE_SECURE=true`.

## Owner-Approved Provisioning & Launch Sequence
1. Register/verify Render, Neon, Cloudflare (R2), Resend, and Google AI Studio accounts under the owner's MFA-protected email.
2. Provision Neon PostgreSQL (TLS `sslmode=require` + backups/PITR).
3. Provision private Cloudflare R2 bucket (enable versioning + scoped API token).
4. Verify sender domain in Resend and create `RESEND_API_KEY`.
5. Configure Render Blueprint ([`render.yaml`](render.yaml)):
   - **`firstpr-api` env vars:** `APP_ENV=production`, `DATABASE_URL`, `SECRET_KEY`, `GEMINI_API_KEY`, `FRONTEND_ORIGINS`, `COOKIE_SECURE=true`, `COOKIE_SAMESITE`, `INVITE_ONLY_REGISTRATION=true`, `BETA_INVITE_CODES`, `R2_BUCKET`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_REGION=auto`, `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM`, `EMAIL_VERIFY_URL_BASE`, `PASSWORD_RESET_URL_BASE`, `PASSWORD_RESET_TTL_MINUTES=30`.
   - **`firstpr-web` env var:** `VITE_API_BASE_URL=https://<firstpr-api-url>`.
6. Run Alembic migrations once against Neon's direct connection URL: `alembic upgrade head` (`0001`–`0005`; migrations never run automatically on startup).
7. Run one-time CLI owner bootstrap (`python -m backend.bootstrap_owner`), then immediately delete `OWNER_BOOTSTRAP_TOKEN`, verify owner email via `/verify-email`, and enroll TOTP MFA.
8. Verify `/health` and `/ready` on `firstpr-api`, and confirm login, session persistence, logout, forgot/reset password, email verification, and SPA route refreshes (`/dashboard`, `/login`, `/verify-email`, `/reset-password`) on `firstpr-web`.
9. Perform backup-restore drill on Neon and execute **PC-OFF acceptance test** with the owner's Windows PC completely powered off.

## Recovery Objectives & Rollback
- **Target RPO:** ≤ 15 minutes (Neon PITR).
- **Target RTO:** ≤ 2 hours.
- **Rollback:** Roll back Render service deploy; for DB issues restore pre-migration Neon branch/PITR snapshot; R2 object versioning protects deleted/overwritten blobs.

## Note on Unused File
- `frontend/vercel.json` is left intact (not deleted) but is **unused** under Render-only hosting. Remove it only if you no longer plan to deploy on Vercel.
