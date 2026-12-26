import { useState, useEffect, useCallback, useRef } from 'react'
import { useSearchParams, useLocation } from 'react-router-dom'
import {
  FileCode2,
  Sparkles,
  AlertTriangle,
  AlertCircle,
  LogIn,
  Trash2,
  RotateCw,
  Clock,
  FolderGit2,
  ShieldAlert,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import LoadingState from '../components/LoadingState'
import RepoFilePicker from '../components/RepoFilePicker'
import CodeSuggestionCard from '../components/CodeSuggestionCard'
import { useAuth } from '../context/AuthContext'
import {
  deleteSuggestionSession,
  fetchRepoTree,
  fetchSuggestionSession,
  fetchSuggestionSessions,
  generateSuggestions,
  parseRepoInput,
  submitSuggestionDecision,
} from '../services/api'

export default function SuggestionsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const { isAuthenticated, loading: authLoading } = useAuth()

  const urlOwner = searchParams.get('owner') || ''
  const urlRepo = searchParams.get('repo') || ''
  const urlIssue = searchParams.get('issue') || ''
  const urlSessionId = searchParams.get('session') || ''

  const [repoSlugInput, setRepoSlugInput] = useState(
    urlOwner && urlRepo ? `${urlOwner}/${urlRepo}` : ''
  )
  const [issueNumInput, setIssueNumInput] = useState(urlIssue)
  const [includeReadme, setIncludeReadme] = useState(false)

  const [tree, setTree] = useState(null)
  const [treeLoading, setTreeLoading] = useState(false)
  const [treeError, setTreeError] = useState('')
  const [selectedPaths, setSelectedPaths] = useState([])

  const [generating, setGenerating] = useState(false)
  const [generateError, setGenerateError] = useState('')
  const [generateErrorStatus, setGenerateErrorStatus] = useState(null)
  const [rateLimitUntilMs, setRateLimitUntilMs] = useState(null)
  const [cooldownSecondsLeft, setCooldownSecondsLeft] = useState(0)

  const [sessions, setSessions] = useState([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [sessionsError, setSessionsError] = useState('')
  const [deleteError, setDeleteError] = useState('')
  const [activeSession, setActiveSession] = useState(null)
  const [sessionLoading, setSessionLoading] = useState(false)
  const [sessionError, setSessionError] = useState('')

  const [decidingId, setDecidingId] = useState(null)
  const [deletingSessionId, setDeletingSessionId] = useState(null)

  const generateAbortRef = useRef(null)
  const generateInFlightRef = useRef(false)
  const generateSeqRef = useRef(0)

  const loadSessions = useCallback(async (signal) => {
    if (!isAuthenticated) {
      setSessions([])
      setSessionsError('')
      return
    }
    setSessionsLoading(true)
    setSessionsError('')
    try {
      const list = await fetchSuggestionSessions({ signal })
      setSessions(list)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        // Preserve previously loaded sessions instead of silently displaying empty history.
        setSessionsError(
          err.message || 'Could not refresh past sessions. Showing last loaded list.'
        )
      }
    } finally {
      if (!signal?.aborted) setSessionsLoading(false)
    }
  }, [isAuthenticated])

  useEffect(() => {
    if (authLoading) return
    const controller = new AbortController()
    loadSessions(controller.signal)
    return () => controller.abort()
  }, [authLoading, loadSessions])

  const loadTree = useCallback(async (owner, repo, signal) => {
    setTreeLoading(true)
    setTreeError('')
    setTree(null)
    setSelectedPaths([])
    try {
      const result = await fetchRepoTree(owner, repo, { signal })
      setTree(result)
    } catch (err) {
      if (err?.name === 'AbortError') return
      setTreeError(err.message || 'Unable to load repository file tree.')
    } finally {
      if (!signal?.aborted) setTreeLoading(false)
    }
  }, [])

  // Sync URL ?owner=...&repo=...&issue=...
  useEffect(() => {
    if (urlOwner && urlRepo) {
      setRepoSlugInput(`${urlOwner}/${urlRepo}`)
    }
    if (urlIssue) {
      setIssueNumInput(urlIssue)
    }

    if (!isAuthenticated || authLoading) return
    if (!urlOwner || !urlRepo) {
      setTree(null)
      setTreeError('')
      return
    }

    const controller = new AbortController()
    loadTree(urlOwner, urlRepo, controller.signal)
    return () => controller.abort()
  }, [urlOwner, urlRepo, urlIssue, isAuthenticated, authLoading, loadTree])

  // Sync URL ?session=...
  useEffect(() => {
    if (!isAuthenticated || authLoading) return
    if (!urlSessionId) {
      setActiveSession(null)
      setSessionError('')
      return
    }

    const controller = new AbortController()
    setSessionLoading(true)
    setSessionError('')
    fetchSuggestionSession(urlSessionId, { signal: controller.signal })
      .then((data) => {
        setActiveSession(data)
      })
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setActiveSession(null)
          setSessionError(err.message || 'Unable to load suggestion session.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setSessionLoading(false)
      })

    return () => controller.abort()
  }, [urlSessionId, isAuthenticated, authLoading])

  useEffect(() => {
    return () => {
      if (generateAbortRef.current) generateAbortRef.current.abort()
    }
  }, [])

  // Countdown timer for HTTP 429 retry cooldown.
  useEffect(() => {
    if (!rateLimitUntilMs) {
      setCooldownSecondsLeft(0)
      return undefined
    }
    const updateRemaining = () => {
      const secs = Math.max(0, Math.ceil((rateLimitUntilMs - Date.now()) / 1000))
      setCooldownSecondsLeft(secs)
      if (secs <= 0) {
        setRateLimitUntilMs(null)
      }
    }
    updateRemaining()
    const timerId = setInterval(updateRemaining, 1000)
    return () => clearInterval(timerId)
  }, [rateLimitUntilMs])

  const handleLoadRepo = (event) => {
    event.preventDefault()
    setGenerateError('')
    setGenerateErrorStatus(null)
    const parsed = parseRepoInput(repoSlugInput)
    const issueNum = Number(issueNumInput)
    if (!parsed) {
      setTreeError('Please enter a valid repository in owner/repo format.')
      return
    }
    const nextParams = { owner: parsed.owner, repo: parsed.repo }
    if (Number.isInteger(issueNum) && issueNum >= 1) {
      nextParams.issue = String(issueNum)
    }
    setSearchParams(nextParams)
  }

  const handleGenerate = async () => {
    // Prevent duplicate concurrent requests and respect active 429 cooldown.
    if (generateInFlightRef.current || cooldownSecondsLeft > 0) {
      return
    }

    const parsed = parseRepoInput(repoSlugInput)
    const issueNum = Number(issueNumInput)
    if (!parsed) {
      setGenerateError('Enter a valid owner/repo repository.')
      setGenerateErrorStatus(null)
      return
    }
    if (!Number.isInteger(issueNum) || issueNum < 1) {
      setGenerateError('Enter a valid positive GitHub issue number.')
      setGenerateErrorStatus(null)
      return
    }
    if (selectedPaths.length === 0) {
      setGenerateError('Select at least 1 eligible file (up to 3) before generating suggestions.')
      setGenerateErrorStatus(null)
      return
    }

    const requestId = ++generateSeqRef.current
    generateInFlightRef.current = true
    const controller = new AbortController()
    generateAbortRef.current = controller

    setGenerating(true)
    setGenerateError('')
    setGenerateErrorStatus(null)
    try {
      const created = await generateSuggestions(
        {
          owner: parsed.owner,
          repo: parsed.repo,
          issue_number: issueNum,
          file_paths: selectedPaths,
          include_readme: includeReadme,
        },
        { signal: controller.signal }
      )
      if (requestId !== generateSeqRef.current) return
      setRateLimitUntilMs(null)
      setActiveSession(created)
      setSearchParams({
        owner: parsed.owner,
        repo: parsed.repo,
        issue: String(issueNum),
        session: String(created.id),
      })
      loadSessions()
    } catch (err) {
      if (err?.name === 'AbortError' || requestId !== generateSeqRef.current) return
      const statusCode = err?.status || null
      setGenerateErrorStatus(statusCode)
      if (statusCode === 429) {
        let resetSeconds = typeof err?.resetAt === 'number' ? err.resetAt : null
        if (!resetSeconds && typeof err?.message === 'string') {
          const match = err.message.match(/Unix timestamp\s+(\d+)/i)
          if (match) resetSeconds = Number(match[1])
        }
        const nowMs = Date.now()
        const targetMs =
          resetSeconds && resetSeconds * 1000 > nowMs
            ? resetSeconds * 1000
            : nowMs + 60_000
        setRateLimitUntilMs(targetMs)
      }
      setGenerateError(err.message || 'Could not generate code suggestions.')
    } finally {
      if (requestId === generateSeqRef.current) {
        generateInFlightRef.current = false
        if (!controller.signal.aborted) setGenerating(false)
      }
    }
  }

  const handleDecision = async (suggestionId, payload) => {
    setDecidingId(suggestionId)
    try {
      const updated = await submitSuggestionDecision(suggestionId, payload)
      setActiveSession((prev) => {
        if (!prev) return prev
        return {
          ...prev,
          suggestions: prev.suggestions.map((item) =>
            item.id === suggestionId
              ? {
                  ...item,
                  status: updated.status,
                  decision_note: updated.decision_note,
                  decided_at: updated.decided_at,
                  approved_content_sha256: updated.approved_content_sha256,
                }
              : item
          ),
        }
      })
      loadSessions()
    } finally {
      setDecidingId(null)
    }
  }

  const handleDeleteSession = async (sessionId) => {
    setDeletingSessionId(sessionId)
    setDeleteError('')
    try {
      await deleteSuggestionSession(sessionId)
      setSessions((prev) => prev.filter((s) => s.id !== sessionId))
      if (activeSession?.id === sessionId) {
        setActiveSession(null)
        const next = {}
        if (urlOwner && urlRepo) {
          next.owner = urlOwner
          next.repo = urlRepo
        }
        if (urlIssue) next.issue = urlIssue
        setSearchParams(next)
      }
    } catch (err) {
      setDeleteError(err.message || 'Could not delete suggestion session. Please try again.')
    } finally {
      setDeletingSessionId(null)
    }
  }

  const returnTo = `${location.pathname}${location.search}`

  return (
    <AppLayout
      eyebrow="Human-in-the-Loop"
      title="AI Code Suggestions"
      subtitle="Select up to 3 repository files, inspect AI-proposed diffs against an immutable commit SHA, and explicitly approve or reject each change."
    >
      {/* Unmistakable safety banner */}
      <div className="mb-6 rounded-xl border border-amber-500/25 bg-amber-500/[0.06] px-4 py-3 flex items-start gap-2.5 text-xs sm:text-sm text-amber-100">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
        <p>
          <strong>AI suggestions only.</strong> No repository files have been modified,
          and no commits or pull requests have been created.
        </p>
      </div>

      {authLoading ? (
        <LoadingState label="Checking session…" count={2} />
      ) : !isAuthenticated ? (
        <EmptyState
          icon={LogIn}
          title="Sign in to use AI Code Suggestions"
          description="Public repository exploration and issue discovery remain open to guests. Sign in to select repository files, generate code suggestions, and record approvals."
          action={
            <div className="flex flex-wrap justify-center gap-2.5">
              <Button variant="primary" size="md" to="/login" state={{ from: returnTo }}>
                Sign In
              </Button>
              <Button variant="secondary" size="md" to="/signup" state={{ from: returnTo }}>
                Create Account
              </Button>
            </div>
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8">
          {/* Main column: File picker + suggestion review */}
          <div className="lg:col-span-8 space-y-6">
            {/* Step 1: Target repository & issue */}
            <form
              onSubmit={handleLoadRepo}
              className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-4"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-zinc-100">
                  1. Target Repository &amp; Issue
                </h2>
                <span className="text-[11px] font-mono text-zinc-500">
                  Max 3 files · 100 KB/file
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                <div className="sm:col-span-7">
                  <label
                    htmlFor="sug-repo"
                    className="block text-[11px] font-medium text-zinc-400 mb-1"
                  >
                    Repository (owner/repo)
                  </label>
                  <input
                    id="sug-repo"
                    type="text"
                    value={repoSlugInput}
                    onChange={(e) => setRepoSlugInput(e.target.value)}
                    placeholder="e.g. pallets/flask"
                    className="h-9 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-xs sm:text-sm font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
                  />
                </div>

                <div className="sm:col-span-3">
                  <label
                    htmlFor="sug-issue"
                    className="block text-[11px] font-medium text-zinc-400 mb-1"
                  >
                    Issue #
                  </label>
                  <input
                    id="sug-issue"
                    type="number"
                    min={1}
                    value={issueNumInput}
                    onChange={(e) => setIssueNumInput(e.target.value)}
                    placeholder="123"
                    className="h-9 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-xs sm:text-sm font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
                  />
                </div>

                <div className="sm:col-span-2 flex items-end">
                  <Button type="submit" variant="secondary" size="sm" className="w-full h-9">
                    Load Tree
                  </Button>
                </div>
              </div>
            </form>

            {/* Step 2: File picker */}
            {(treeLoading || treeError || tree) && (
              <div className="space-y-4">
                <RepoFilePicker
                  tree={tree}
                  loading={treeLoading}
                  error={treeError}
                  selectedPaths={selectedPaths}
                  onChangeSelected={setSelectedPaths}
                  onRetry={() => {
                    const parsed = parseRepoInput(repoSlugInput)
                    if (parsed) loadTree(parsed.owner, parsed.repo)
                  }}
                />

                {tree && (
                  <div className="rounded-xl border border-white/[0.08] bg-[#0f0f12] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <label className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={includeReadme}
                        onChange={(e) => setIncludeReadme(e.target.checked)}
                        className="h-4 w-4 rounded border-white/20 bg-zinc-900 text-emerald-500 accent-emerald-500"
                      />
                      <span>Include repository README excerpt as context</span>
                    </label>

                    <Button
                      variant="primary"
                      size="md"
                      onClick={handleGenerate}
                      disabled={generating || selectedPaths.length === 0 || cooldownSecondsLeft > 0}
                    >
                      <Sparkles className="h-4 w-4" />
                      {generating
                        ? 'Generating Suggestions…'
                        : cooldownSecondsLeft > 0
                        ? `Wait ${cooldownSecondsLeft}s`
                        : 'Generate Suggestions'}
                    </Button>
                  </div>
                )}
              </div>
            )}

            {/* Generation loading / error */}
            {generating && (
              <LoadingState
                label="Fetching authoritative issue & files at pinned commit SHA, generating proposals, and computing diffs…"
                count={2}
              />
            )}

            {!generating && generateError && (
              <div
                role="alert"
                className={`rounded-xl border p-4 flex items-start justify-between gap-3 text-sm ${
                  generateErrorStatus === 429
                    ? 'border-amber-500/30 bg-amber-500/[0.07] text-amber-100'
                    : 'border-red-500/25 bg-red-500/[0.08] text-red-200'
                }`}
              >
                <div className="flex items-start gap-2.5">
                  {generateErrorStatus === 429 ? (
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                  ) : (
                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                  )}
                  <div>
                    <p className="font-medium">
                      {generateErrorStatus === 429
                        ? 'Rate limit reached'
                        : 'Could not generate suggestions'}
                    </p>
                    <p
                      className={`mt-1 text-xs ${
                        generateErrorStatus === 429 ? 'text-amber-100/85' : 'text-red-200/85'
                      }`}
                    >
                      {generateError}
                    </p>
                    {generateErrorStatus === 429 && cooldownSecondsLeft > 0 && rateLimitUntilMs && (
                      <p className="mt-1.5 text-[11px] font-mono text-amber-300">
                        Retry available in {cooldownSecondsLeft}s (at{' '}
                        {new Date(rateLimitUntilMs).toLocaleTimeString()}).
                      </p>
                    )}
                  </div>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={handleGenerate}
                  disabled={generating || cooldownSecondsLeft > 0}
                >
                  <RotateCw className="h-3.5 w-3.5" />
                  {cooldownSecondsLeft > 0 ? `Retry (${cooldownSecondsLeft}s)` : 'Retry'}
                </Button>
              </div>
            )}

            {/* Session view */}
            {sessionLoading && (
              <LoadingState label="Loading saved suggestion session…" count={2} />
            )}

            {!sessionLoading && sessionError && (
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 text-sm text-red-200"
              >
                {sessionError}
              </div>
            )}

            {!sessionLoading && activeSession && (
              <div className="space-y-5">
                {/* Authoritative GitHub metadata separated from AI summary */}
                <div className="rounded-2xl border border-white/[0.1] bg-zinc-900/50 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center rounded-full border border-white/[0.12] bg-zinc-950 px-2.5 py-0.5 text-[10px] font-mono uppercase tracking-wider text-zinc-300">
                      Authoritative GitHub Snapshot
                    </span>
                    <span className="text-xs font-mono text-zinc-400">
                      {activeSession.github_source.base_ref} @{' '}
                      <span className="text-emerald-300">
                        {activeSession.github_source.base_commit_sha.slice(0, 7)}
                      </span>
                    </span>
                  </div>

                  <p className="text-xs font-mono text-zinc-400">
                    {activeSession.github_source.repository} ·{' '}
                    <span className="text-emerald-400">
                      #{activeSession.github_source.issue_number}
                    </span>
                  </p>
                  <h2 className="text-lg font-semibold text-zinc-50">
                    {activeSession.github_source.issue_title}
                  </h2>

                  <div className="pt-3 border-t border-white/[0.07] space-y-2">
                    <p className="text-xs font-medium text-emerald-300 inline-flex items-center gap-1.5">
                      <Sparkles className="h-3.5 w-3.5" />
                      AI Overall Summary ({activeSession.model})
                    </p>
                    <p className="text-sm text-zinc-300 leading-relaxed">
                      {activeSession.overall_summary}
                    </p>
                    <p className="text-xs text-zinc-500 flex items-start gap-1.5">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-400/80" />
                      <span>Limitations: {activeSession.limitations}</span>
                    </p>
                  </div>
                </div>

                {/* Individual suggestion cards */}
                {activeSession.suggestions.length === 0 ? (
                  <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 text-center space-y-2">
                    <FileCode2 className="h-6 w-6 mx-auto text-zinc-500" />
                    <p className="text-sm font-semibold text-zinc-100">
                      No code changes proposed
                    </p>
                    <p className="text-xs text-zinc-400 max-w-md mx-auto leading-relaxed">
                      The selected file(s) did not appear to require changes for this issue.
                      Review the summary and limitations above, or try selecting more relevant files.
                    </p>
                  </div>
                ) : (
                  <div className="space-y-4">
                    {activeSession.suggestions.map((sug) => (
                      <CodeSuggestionCard
                        key={sug.id}
                        suggestion={sug}
                        onSubmitDecision={handleDecision}
                        deciding={decidingId === sug.id}
                      />
                    ))}
                  </div>
                )}
              </div>
            )}

            {!treeLoading && !tree && !activeSession && !sessionLoading && (
              <EmptyState
                icon={FileCode2}
                title="Select a repository and issue to begin"
                description="Enter a public GitHub repository and issue number above, or click Suggest Code from Issue Discovery or Bookmarked Issues."
              />
            )}
          </div>

          {/* Right column: Past Suggestion Sessions */}
          <aside className="lg:col-span-4 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-zinc-100">
                Past Sessions
              </h2>
              <span className="text-xs font-mono text-zinc-500">
                {sessions.length}
              </span>
            </div>

            {sessionsError && (
              <div
                role="alert"
                className="rounded-xl border border-amber-500/25 bg-amber-500/[0.07] p-3 text-xs text-amber-200 flex items-start gap-2"
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-400" />
                <span>{sessionsError}</span>
              </div>
            )}

            {deleteError && (
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200 flex items-start gap-2"
              >
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-red-400" />
                <span>{deleteError}</span>
              </div>
            )}

            {sessionsLoading ? (
              <div className="rounded-xl border border-white/[0.07] bg-[#0f0f12] p-4 text-xs text-zinc-400">
                Loading sessions…
              </div>
            ) : sessions.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/[0.1] bg-[#0f0f12]/70 p-5 text-center text-xs text-zinc-500">
                <FolderGit2 className="h-5 w-5 mx-auto mb-2 text-zinc-600" />
                No suggestion sessions saved yet.
              </div>
            ) : (
              <div className="space-y-2.5">
                {sessions.map((s) => {
                  const isActive = activeSession?.id === s.id
                  return (
                    <div
                      key={s.id}
                      className={`rounded-xl border p-3.5 transition-colors ${
                        isActive
                          ? 'border-emerald-500/35 bg-emerald-500/[0.07]'
                          : 'border-white/[0.08] bg-[#0f0f12] hover:border-white/[0.15]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setSearchParams({
                              owner: s.owner,
                              repo: s.repo,
                              issue: String(s.issue_number),
                              session: String(s.id),
                            })
                          }
                          className="text-left min-w-0 flex-1 cursor-pointer"
                        >
                          <p className="text-xs font-mono text-emerald-300 truncate">
                            {s.owner}/{s.repo}#{s.issue_number}
                          </p>
                          <p className="mt-1 text-xs font-medium text-zinc-100 line-clamp-2">
                            {s.issue_title}
                          </p>
                        </button>

                        <button
                          type="button"
                          onClick={() => handleDeleteSession(s.id)}
                          disabled={deletingSessionId === s.id}
                          aria-label={`Delete session ${s.id}`}
                          className="p-1 text-zinc-500 hover:text-red-300 transition-colors cursor-pointer disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
                        <div className="flex items-center gap-1.5">
                          <span className="text-amber-300">{s.pending_count} pending</span>
                          <span className="text-zinc-600">·</span>
                          <span className="text-emerald-300">{s.approved_count} approved</span>
                          <span className="text-zinc-600">·</span>
                          <span className="text-red-300">{s.rejected_count} rejected</span>
                        </div>
                        <span className="inline-flex items-center gap-1 text-zinc-500">
                          <Clock className="h-3 w-3" />
                          {new Date(s.created_at).toLocaleDateString()}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </aside>
        </div>
      )}
    </AppLayout>
  )
}
