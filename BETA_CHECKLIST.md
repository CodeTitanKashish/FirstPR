# FirstPR — Controlled Beta Testing Checklist & Bug-Report Template

> **Status:** Prepared for invite-only beta once staging/production cloud deployment is approved and completed. Real-user beta testing has **not** started yet.

## Beta Safety Controls
- **Access:** Invite-only; owner controls account approvals, cloud billing, and secrets.
- **Rate Limits:** Shared DB-backed limits (`mentor`: 5/min, 20/hr; `suggestions`: 3/min, 10/hr per user).
- **No Auto-Writes:** FirstPR never creates GitHub commits, branches, pushes, or pull requests automatically.
- **Feature Kill-Switches:** Set `GEMINI_API_KEY=""` (disables AI Mentor & Suggestions cleanly with `503`) without affecting exploration or saved workspaces.
- **Privacy:** Logs never record passwords, cookies, API keys, or raw repository file content.

---

## Beta Testing Checklist
1. **Registration & Login:** Create a test account, log out, log back in, refresh page (session persists via `HttpOnly` cookie).
2. **Guest Exploration:** Sign out and confirm `/explore` and `/issues` work for guests while `/saved`, `/bookmarks`, `/suggestions`, `/contributions`, and `/pull-requests` prompt sign-in.
3. **Repository & Issue Discovery:** Search a public repo (e.g., `pallets/flask`), open details, filter `good first issue`, bookmark an issue.
4. **AI Issue Mentor:** Click **Ask Mentor** on a real issue; verify structured beginner-friendly explanation with evidence badges (`Verified` / `Inferred` / `Suggested`).
5. **Code Suggestions:** Select 1–3 eligible files on `/suggestions`, generate suggestions, inspect Original / Proposed / Diff views.
6. **Human Approval / Rejection:** Approve one suggestion and reject another (with optional note); confirm reload preserves status.
7. **Contribution Preparation:** On `/contributions`, prepare the approved suggestion; confirm rejected/pending suggestions are excluded and remote snapshot verification runs.
8. **Validation:** Inspect integrity checklist and syntax checks; confirm unsupported project test execution is honestly marked `not_run` / `unsupported`.
9. **PR Preparation:** On `/pull-requests`, create a draft PR package, edit title/branch/description, test Copy buttons, approve package, verify fields lock.
10. **Logout & Account Isolation:** Sign in as a second test account and verify zero visibility into Account 1's saved repos, bookmarks, suggestions, contributions, or PR packages.

---

## Bug-Report Template
> **Important:** Do **not** include passwords, session cookies, API keys, access tokens, private repository contents, or unnecessary personal information.

- **Bug Title:**
- **Severity:** Low / Medium / High / Critical
- **Browser / Device:** (e.g., Chrome 131 on Windows 11, Safari on iOS)
- **Steps to Reproduce:**
  1.
  2.
  3.
- **Expected Behavior:**
- **Actual Behavior:**
- **Screenshot or Sanitized Error Message:**
