# FirstPR Cloud Deployment & Recovery Runbook

> **Status:** Preparation only. No cloud resources have been provisioned or deployed.

## Target Architecture (Zero PC Dependency)
- **Frontend:** Cloudflare Pages (`app.<domain>`) — build `frontend/` with `VITE_API_BASE_URL=https://api.<domain>`
- **Backend:** Render always-on Docker Web Service (`api.<domain>`) using `Dockerfile` & `render.yaml`
- **Database:** Managed PostgreSQL (Neon or Render Postgres) with TLS & 7–14 day PITR
- **Object Storage:** Private Cloudflare R2 bucket with object versioning (zero public ACLs)
- **Estimated MVP Cost:** ~$26–50/mo + domain (~$10–15/yr)

## Owner-Approved Provisioning & Launch Sequence
1. Register/verify Cloudflare, Render, Postgres, and Gemini accounts under the owner's MFA-protected email.
2. Provision managed PostgreSQL (enable PITR + daily backups).
3. Provision private Cloudflare R2 bucket (enable versioning + scoped API token).
4. Set all encrypted secrets in Render (`APP_ENV=production`, `DATABASE_URL`, `SECRET_KEY`, `GEMINI_API_KEY`, `FRONTEND_ORIGINS`, `COOKIE_SECURE=true`, `R2_*`).
5. Run Alembic migrations: `alembic upgrade head` (migrations never run automatically on startup).
6. Run one-time CLI owner bootstrap (`python -m backend.bootstrap_owner`), then immediately delete `OWNER_BOOTSTRAP_TOKEN`.
7. Deploy Render backend (`/health` and `/ready` green) and Cloudflare Pages frontend.
8. Perform staging backup-restore drill (verify row counts, singleton owner constraint, SHA-256 digests).
9. Execute **PC-OFF acceptance test** with the owner's Windows PC completely powered off.

## Recovery Objectives & Rollback
- **Target RPO:** ≤ 15 minutes (Postgres PITR).
- **Target RTO:** ≤ 2 hours.
- **Rollback:** Roll back Render container image tag; for DB issues restore pre-migration PITR snapshot; R2 object versioning protects deleted/overwritten blobs.

## Vercel Same-Origin `/api` Proxy (Keeps `COOKIE_SAMESITE=lax`)
Leave `VITE_API_BASE_URL` **empty** in Vercel so `frontend/src/services/api.js` sends relative `/api/...` requests.
Once the Render backend URL (`https://<your-render-service>.onrender.com`) is assigned, prepend these rewrites **before** the SPA fallback rule in `frontend/vercel.json`:

```json
{
  "source": "/api/:path*",
  "destination": "https://<your-render-service>.onrender.com/api/:path*"
},
{
  "source": "/health",
  "destination": "https://<your-render-service>.onrender.com/health"
},
{
  "source": "/ready",
  "destination": "https://<your-render-service>.onrender.com/ready"
}
```
