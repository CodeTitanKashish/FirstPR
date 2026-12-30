/**
 * FirstPR Frontend API Client
 *
 * Centralized HTTP communication layer for the FastAPI backend.
 * - Uses relative /api routes proxied by Vite (see vite.config.js) in development
 *   and VITE_API_BASE_URL in production.
 * - Always sends cookies via `credentials: 'include'` for HttpOnly session auth.
 * - Never stores session tokens in localStorage.
 * - Normalizes HTTP, network, and invalid JSON errors consistently.
 */
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')

let unauthorizedHandler = null

/**
 * Register a callback invoked whenever an authenticated API request returns 401
 * so AuthContext can clear stale client-side auth state automatically.
 */
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
}

/**
 * Validate internal redirect paths to prevent open redirects.
 */
export function getSafeRedirectPath(value, fallback = '/dashboard') {
  if (typeof value !== 'string') return fallback
  const trimmed = value.trim()
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return fallback
  return trimmed
}

/**
 * Parse an "owner/repo" string (or full GitHub URL) into { owner, repo }.
 */
export function parseRepoInput(input) {
  const trimmed = (input || '').trim()
  if (!trimmed) return null

  const cleaned = trimmed
    .replace(/^https?:\/\/(www\.)?github\.com\//i, '')
    .split(/[?#]/)[0]
    .replace(/\.git$/i, '')
    .replace(/^\/+|\/+$/g, '')

  const parts = cleaned.split('/').filter(Boolean)
  if (parts.length < 2) return null

  const owner = parts[0].trim()
  const repo = parts[1].trim()
  if (!owner || !repo) return null

  return { owner, repo }
}

function extractErrorMessage(payload, status) {
  if (typeof payload?.detail === 'string' && payload.detail.trim()) {
    return payload.detail
  }
  if (
    payload?.detail &&
    typeof payload.detail === 'object' &&
    !Array.isArray(payload.detail) &&
    typeof payload.detail.message === 'string' &&
    payload.detail.message.trim()
  ) {
    return payload.detail.message
  }
  if (Array.isArray(payload?.detail) && payload.detail.length > 0) {
    return payload.detail
      .map((item) => item?.msg?.replace(/^Value error,\s*/i, '') || 'Invalid input.')
      .join(' ')
  }
  if (status === 401) {
    return 'Your session has expired or you are not signed in. Please sign in and try again.'
  }
  if (status === 429) {
    return 'Rate limit exceeded. Please wait and try again later.'
  }
  if (status >= 500) {
    return 'The server encountered an error while processing your request. Please try again.'
  }
  return `Request failed with status ${status}. Please try again.`
}

async function parseJsonSafely(response) {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

const inflightGets = new Map()

async function apiRequest(
  path,
  {
    method = 'GET',
    body = undefined,
    headers = {},
    notifyOn401 = false,
    allow401Null = false,
    signal = undefined,
    dedupeInFlight = false,
  } = {}
) {
  if (dedupeInFlight && method === 'GET' && body === undefined) {
    const key = `${API_BASE}${path}`
    let sharedPromise = inflightGets.get(key)
    if (!sharedPromise) {
      sharedPromise = apiRequest(path, {
        method,
        headers,
        notifyOn401,
        allow401Null,
      }).finally(() => {
        inflightGets.delete(key)
      })
      inflightGets.set(key, sharedPromise)
    }
    if (!signal) {
      return sharedPromise
    }
    return new Promise((resolve, reject) => {
      if (signal.aborted) {
        reject(new DOMException('The operation was aborted.', 'AbortError'))
        return
      }
      const onAbort = () => {
        reject(new DOMException('The operation was aborted.', 'AbortError'))
      }
      signal.addEventListener('abort', onAbort, { once: true })
      sharedPromise.then(
        (value) => {
          signal.removeEventListener('abort', onAbort)
          if (!signal.aborted) resolve(value)
        },
        (err) => {
          signal.removeEventListener('abort', onAbort)
          if (!signal.aborted) reject(err)
        }
      )
    })
  }

  const requestHeaders = {
    Accept: 'application/json',
    ...headers,
  }

  let serializedBody = undefined
  if (body !== undefined) {
    requestHeaders['Content-Type'] = 'application/json'
    serializedBody = JSON.stringify(body)
  }

  let response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: 'include',
      headers: requestHeaders,
      body: serializedBody,
      signal,
    })
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw err
    }
    const networkError = new Error(
      'Unable to reach the FirstPR server. Please check your connection and confirm the backend is running.'
    )
    networkError.isNetworkError = true
    throw networkError
  }

  if (response.status === 401) {
    if (notifyOn401 && unauthorizedHandler) {
      unauthorizedHandler()
    }
    if (allow401Null) {
      return null
    }
  }

  const payload = await parseJsonSafely(response)

  if (!response.ok) {
    const error = new Error(extractErrorMessage(payload, response.status))
    error.status = response.status
    const resetHeader = response.headers.get('X-RateLimit-Reset')
    if (resetHeader && /^\d+$/.test(resetHeader.trim())) {
      error.resetAt = Number(resetHeader.trim())
    }
    throw error
  }

  if (payload === null && response.status !== 204) {
    const invalidJsonError = new Error('Received an unexpected response format from the server.')
    invalidJsonError.status = response.status
    throw invalidJsonError
  }

  return payload
}

/**
 * Auth API helpers (HttpOnly cookie sessions)
 */
export function registerUser({
  full_name,
  email,
  password,
  confirm_password,
  terms_accepted,
  invite_code = null,
}) {
  const body = {
    full_name,
    email,
    password,
    confirm_password,
    terms_accepted,
  }
  if (typeof invite_code === 'string' && invite_code.trim()) {
    body.invite_code = invite_code.trim()
  }
  return apiRequest('/api/auth/register', {
    method: 'POST',
    body,
  })
}

export function loginUser({ email, password, remember_me = false }) {
  return apiRequest('/api/auth/login', {
    method: 'POST',
    body: { email, password, remember_me },
  })
}

export function logoutUser() {
  return apiRequest('/api/auth/logout', {
    method: 'POST',
  })
}

export function requestPasswordReset({ email }) {
  return apiRequest('/api/auth/forgot-password', {
    method: 'POST',
    body: { email },
  })
}

export function resetPassword({ token, password, confirm_password }) {
  return apiRequest('/api/auth/reset-password', {
    method: 'POST',
    body: { token, password, confirm_password },
  })
}

export function confirmEmailVerification({ token }) {
  return apiRequest('/api/owner/email/confirm', {
    method: 'POST',
    body: { token },
  })
}

export function fetchCurrentUser() {
  return apiRequest('/api/auth/me', {
    method: 'GET',
    allow401Null: true,
  })
}

/**
 * Public GitHub Repository Explorer & Issue Discovery helpers
 */
export function fetchRepository(owner, repo, { signal } = {}) {
  return apiRequest(
    `/api/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}`,
    { method: 'GET', signal }
  )
}

export function fetchRepositoryIssues(
  owner,
  repo,
  { label = '', perPage = 10, beginnerFriendly = false, signal } = {}
) {
  const params = new URLSearchParams()
  params.set('per_page', String(perPage))
  if (label.trim()) params.set('label', label.trim())
  if (beginnerFriendly) params.set('beginner_friendly', 'true')

  return apiRequest(
    `/api/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/issues?${params.toString()}`,
    { method: 'GET', signal }
  )
}

/**
 * Personal Workspace API helpers (authenticated, SQLite-backed)
 */
export function fetchSavedRepositories({ signal } = {}) {
  return apiRequest('/api/user/saved-repositories', {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function saveRepository({ owner, repo, html_url, description }) {
  return apiRequest('/api/user/saved-repositories', {
    method: 'POST',
    notifyOn401: true,
    body: {
      owner,
      repo,
      html_url,
      description: description || null,
    },
  })
}

export function deleteSavedRepository(repositoryId) {
  return apiRequest(`/api/user/saved-repositories/${encodeURIComponent(repositoryId)}`, {
    method: 'DELETE',
    notifyOn401: true,
  })
}

export function fetchBookmarkedIssues({ signal } = {}) {
  return apiRequest('/api/user/bookmarked-issues', {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function bookmarkIssue({
  owner,
  repo,
  issue_number,
  title,
  html_url,
  description_preview,
  labels,
}) {
  return apiRequest('/api/user/bookmarked-issues', {
    method: 'POST',
    notifyOn401: true,
    body: {
      owner,
      repo,
      issue_number,
      title,
      html_url,
      description_preview: description_preview || null,
      labels: Array.isArray(labels) ? labels : [],
    },
  })
}

export function deleteBookmarkedIssue(bookmarkId) {
  return apiRequest(`/api/user/bookmarked-issues/${encodeURIComponent(bookmarkId)}`, {
    method: 'DELETE',
    notifyOn401: true,
  })
}

/**
 * AI Issue Mentor API helpers (Phase 6 — authoritative GitHub lookup, auth required)
 */
export function fetchMentorStatus({ signal } = {}) {
  return apiRequest('/api/mentor/status', {
    method: 'GET',
    signal,
  })
}

export function explainIssue(
  { owner, repo, issue_number, include_repo_context = true },
  { signal } = {}
) {
  // Send ONLY authoritative identifiers — never client-supplied issue title or body.
  return apiRequest('/api/mentor/explain', {
    method: 'POST',
    notifyOn401: true,
    signal,
    body: {
      owner,
      repo,
      issue_number,
      include_repo_context: Boolean(include_repo_context),
    },
  })
}

/**
 * AI Code Suggestions + Human Approval API helpers (Phase 7 — auth required)
 */
export function fetchSuggestionStatus({ signal } = {}) {
  return apiRequest('/api/suggestions/status', {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function fetchRepoTree(owner, repo, { ref = '', path = '', signal } = {}) {
  const params = new URLSearchParams()
  if (ref && ref.trim()) params.set('ref', ref.trim())
  if (path && path.trim()) params.set('path', path.trim())
  const qs = params.toString()
  const suffix = qs ? `?${qs}` : ''

  return apiRequest(
    `/api/suggestions/repo-tree/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}${suffix}`,
    {
      method: 'GET',
      notifyOn401: true,
      signal,
      dedupeInFlight: true,
    }
  )
}

export function generateSuggestions(
  { owner, repo, issue_number, file_paths, include_readme = false },
  { signal } = {}
) {
  // Send ONLY identifiers and selected file paths — backend fetches authoritative content.
  return apiRequest('/api/suggestions/generate', {
    method: 'POST',
    notifyOn401: true,
    signal,
    body: {
      owner,
      repo,
      issue_number,
      file_paths,
      include_readme: Boolean(include_readme),
    },
  })
}

export function fetchSuggestionSessions({ signal } = {}) {
  return apiRequest('/api/suggestions/sessions', {
    method: 'GET',
    notifyOn401: true,
    signal,
    dedupeInFlight: true,
  })
}

export function fetchSuggestionSession(sessionId, { signal } = {}) {
  return apiRequest(
    `/api/suggestions/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'GET',
      notifyOn401: true,
      signal,
    }
  )
}

export function submitSuggestionDecision(
  suggestionId,
  {
    decision,
    decision_note = null,
    confirm_base_commit_sha = null,
    confirm_original_blob_sha = null,
  }
) {
  return apiRequest(
    `/api/suggestions/${encodeURIComponent(suggestionId)}/decision`,
    {
      method: 'POST',
      notifyOn401: true,
      body: {
        decision,
        decision_note: decision_note?.trim() || null,
        confirm_base_commit_sha: confirm_base_commit_sha || null,
        confirm_original_blob_sha: confirm_original_blob_sha || null,
      },
    }
  )
}

export function deleteSuggestionSession(sessionId) {
  return apiRequest(
    `/api/suggestions/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: 'DELETE',
      notifyOn401: true,
    }
  )
}

// ---------------------------------------------------------------------------
// Phase 8: Contribution Preparation & Validation
// ---------------------------------------------------------------------------

export function fetchApprovedSuggestions({ signal } = {}) {
  return apiRequest('/api/contributions/approved', {
    method: 'GET',
    notifyOn401: true,
    signal,
    dedupeInFlight: true,
  })
}

export function prepareContribution(
  { session_id, suggestion_ids },
  { signal } = {}
) {
  return apiRequest('/api/contributions/prepare', {
    method: 'POST',
    notifyOn401: true,
    signal,
    body: {
      session_id,
      suggestion_ids,
    },
  })
}

export function fetchContributionPreparations({ signal } = {}) {
  return apiRequest('/api/contributions/sessions', {
    method: 'GET',
    notifyOn401: true,
    signal,
    dedupeInFlight: true,
  })
}

export function fetchContributionDetail(preparationId, { signal } = {}) {
  return apiRequest(
    `/api/contributions/${encodeURIComponent(preparationId)}`,
    {
      method: 'GET',
      notifyOn401: true,
      signal,
    }
  )
}

export function validateContribution(
  preparationId,
  { run_project_tests = false } = {}
) {
  return apiRequest(
    `/api/contributions/${encodeURIComponent(preparationId)}/validate`,
    {
      method: 'POST',
      notifyOn401: true,
      body: { run_project_tests: Boolean(run_project_tests) },
    }
  )
}

export function deleteContributionPreparation(preparationId) {
  return apiRequest(
    `/api/contributions/${encodeURIComponent(preparationId)}`,
    {
      method: 'DELETE',
      notifyOn401: true,
    }
  )
}

// ---------------------------------------------------------------------------
// Pull Request Preparation & Review (no commits, pushes, or GitHub PR writes)
// ---------------------------------------------------------------------------

export function fetchEligiblePRPreparations({ signal } = {}) {
  return apiRequest('/api/pr-preparations/eligible', {
    method: 'GET',
    notifyOn401: true,
    signal,
    dedupeInFlight: true,
  })
}

export function createPRPreparation(
  { preparation_id, proposed_branch_name = null, pr_title = null, pr_body = null },
  { signal } = {}
) {
  const body = { preparation_id }
  if (proposed_branch_name?.trim()) body.proposed_branch_name = proposed_branch_name.trim()
  if (pr_title?.trim()) body.pr_title = pr_title.trim()
  if (pr_body?.trim()) body.pr_body = pr_body.trim()
  return apiRequest('/api/pr-preparations/', {
    method: 'POST',
    notifyOn401: true,
    signal,
    body,
  })
}

export function fetchPRPreparations({ signal } = {}) {
  return apiRequest('/api/pr-preparations/', {
    method: 'GET',
    notifyOn401: true,
    signal,
    dedupeInFlight: true,
  })
}

export function fetchPRPreparationDetail(prId, { signal } = {}) {
  return apiRequest(`/api/pr-preparations/${encodeURIComponent(prId)}`, {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function updatePRPreparation(
  prId,
  { proposed_branch_name = null, pr_title = null, pr_body = null }
) {
  const body = {}
  if (proposed_branch_name !== null) body.proposed_branch_name = proposed_branch_name
  if (pr_title !== null) body.pr_title = pr_title
  if (pr_body !== null) body.pr_body = pr_body
  return apiRequest(`/api/pr-preparations/${encodeURIComponent(prId)}`, {
    method: 'PATCH',
    notifyOn401: true,
    body,
  })
}

export function decidePRPreparation(
  prId,
  { decision, confirm_package_sha256, approval_note = null }
) {
  return apiRequest(`/api/pr-preparations/${encodeURIComponent(prId)}/decision`, {
    method: 'POST',
    notifyOn401: true,
    body: {
      decision,
      confirm_package_sha256,
      approval_note: approval_note?.trim() || null,
    },
  })
}

export function deletePRPreparation(prId) {
  return apiRequest(`/api/pr-preparations/${encodeURIComponent(prId)}`, {
    method: 'DELETE',
    notifyOn401: true,
  })
}

/**
 * Local storage helpers for non-sensitive UI state only (never auth tokens).
 */
const RECENT_REPOS_KEY = 'firstpr_recent_repos'
const CHECKLIST_KEY = 'firstpr_getting_started'

export function getRecentRepos() {
  try {
    const raw = localStorage.getItem(RECENT_REPOS_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function saveRecentRepo(repo) {
  try {
    const existing = getRecentRepos().filter(
      (item) => `${item.owner}/${item.name}`.toLowerCase() !== `${repo.owner}/${repo.name}`.toLowerCase()
    )
    const entry = {
      owner: repo.owner,
      name: repo.name,
      description: repo.description,
      stars: repo.stars,
      html_url: repo.html_url,
      visited_at: new Date().toISOString(),
    }
    localStorage.setItem(RECENT_REPOS_KEY, JSON.stringify([entry, ...existing].slice(0, 6)))
  } catch {
    // Ignore storage quota or privacy-mode errors
  }
}

export function getChecklistState() {
  try {
    const raw = localStorage.getItem(CHECKLIST_KEY)
    return raw ? JSON.parse(raw) : {}
  } catch {
    return {}
  }
}

export function saveChecklistState(state) {
  try {
    localStorage.setItem(CHECKLIST_KEY, JSON.stringify(state))
  } catch {
    // Ignore storage errors
  }
}

/**
 * Owner Control Center API helpers (backend require_owner() is authoritative)
 */
export function fetchOwnerOverview({ signal } = {}) {
  return apiRequest('/api/owner/overview', {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function fetchOwnerUsers({ limit = 25, offset = 0, role = '', search = '', signal } = {}) {
  const params = new URLSearchParams()
  params.set('limit', String(limit))
  params.set('offset', String(offset))
  if (role) params.set('role', role)
  if (search.trim()) params.set('search', search.trim())
  return apiRequest(`/api/owner/users?${params.toString()}`, {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function revokeOwnerUserSessions(userId) {
  return apiRequest(`/api/owner/users/${encodeURIComponent(userId)}/revoke-sessions`, {
    method: 'POST',
    notifyOn401: true,
  })
}

export function fetchOwnerAuditLogs({
  limit = 50,
  offset = 0,
  action = '',
  actorUserId = '',
  signal,
} = {}) {
  const params = new URLSearchParams()
  params.set('limit', String(limit))
  params.set('offset', String(offset))
  if (action.trim()) params.set('action', action.trim())
  if (String(actorUserId).trim()) params.set('actor_user_id', String(actorUserId).trim())
  return apiRequest(`/api/owner/audit-logs?${params.toString()}`, {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function enrollOwnerMfa() {
  return apiRequest('/api/owner/mfa/enroll', {
    method: 'POST',
    notifyOn401: true,
  })
}

export function verifyOwnerMfa({ code }) {
  return apiRequest('/api/owner/mfa/verify', {
    method: 'POST',
    notifyOn401: true,
    body: { code },
  })
}

export function consumeOwnerRecoveryCode({ code }) {
  return apiRequest('/api/owner/recovery/consume', {
    method: 'POST',
    notifyOn401: true,
    body: { code },
  })
}

export function requestOwnerEmailVerification() {
  return apiRequest('/api/owner/email/request-verification', {
    method: 'POST',
    notifyOn401: true,
  })
}

export function fetchOwnerInvitations({ signal } = {}) {
  return apiRequest('/api/owner/invitations', {
    method: 'GET',
    notifyOn401: true,
    signal,
  })
}

export function createOwnerInvitation({ maxUses = 1, expiresAt = null } = {}) {
  const body = { max_uses: Number(maxUses) }
  if (expiresAt) {
    body.expires_at = expiresAt
  }
  return apiRequest('/api/owner/invitations', {
    method: 'POST',
    notifyOn401: true,
    body,
  })
}

export function revokeOwnerInvitation(invitationId) {
  return apiRequest(`/api/owner/invitations/${encodeURIComponent(invitationId)}/revoke`, {
    method: 'POST',
    notifyOn401: true,
  })
}

export function fetchServiceHealth({ signal } = {}) {
  return apiRequest('/health', { method: 'GET', signal })
}

export function fetchServiceReadiness({ signal } = {}) {
  return apiRequest('/ready', { method: 'GET', signal })
}
