import { useState, useEffect, useCallback, useRef } from 'react'
import { useLocation } from 'react-router-dom'
import {
  X,
  Sparkles,
  AlertCircle,
  RotateCw,
  LogIn,
  Clock,
  ServerCrash,
  SearchX,
  FileCode2,
} from 'lucide-react'
import Button from './Button'
import MentorReport from './MentorReport'
import { useAuth } from '../context/AuthContext'
import { explainIssue } from '../services/api'

function getErrorMeta(error) {
  const status = error?.status
  if (status === 401) {
    return {
      icon: LogIn,
      title: 'Sign in required',
      detail: 'Please sign in to use the AI Issue Mentor.',
      canRetry: false,
      needsAuth: true,
    }
  }
  if (status === 503) {
    return {
      icon: ServerCrash,
      title: 'AI Mentor temporarily unavailable',
      detail:
        error?.message ||
        'The AI Issue Mentor is not configured or the model is experiencing high demand. Please retry shortly.',
      canRetry: true,
      needsAuth: false,
    }
  }
  if (status === 429) {
    return {
      icon: Clock,
      title: 'Rate limit reached',
      detail:
        error?.message ||
        'You have reached the mentor request limit. Please wait a moment before trying again.',
      canRetry: true,
      needsAuth: false,
    }
  }
  if (status === 404) {
    return {
      icon: SearchX,
      title: 'Issue not found on GitHub',
      detail:
        error?.message ||
        'The requested public repository or issue could not be found on GitHub.',
      canRetry: false,
      needsAuth: false,
    }
  }
  return {
    icon: AlertCircle,
    title: 'Could not generate mentor guidance',
    detail:
      error?.message ||
      'An unexpected error occurred while talking to the AI Issue Mentor.',
    canRetry: true,
    needsAuth: false,
  }
}

export default function MentorDrawer({ open, target, onClose }) {
  const { isAuthenticated, loading: authLoading } = useAuth()
  const location = useLocation()
  const closeButtonRef = useRef(null)

  const [includeRepoContext, setIncludeRepoContext] = useState(true)
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  const abortRef = useRef(null)

  const runExplain = useCallback(
    async (ctxFlag) => {
      if (!target?.owner || !target?.repo || !target?.issue_number) return

      if (abortRef.current) {
        abortRef.current.abort()
      }
      const controller = new AbortController()
      abortRef.current = controller

      setLoading(true)
      setError(null)
      setData(null)

      try {
        const result = await explainIssue(
          {
            owner: target.owner,
            repo: target.repo,
            issue_number: target.issue_number,
            include_repo_context: ctxFlag,
          },
          { signal: controller.signal }
        )
        setData(result)
      } catch (err) {
        if (err?.name === 'AbortError') return
        setError(err)
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    },
    [target]
  )

  useEffect(() => {
    if (!open) {
      if (abortRef.current) abortRef.current.abort()
      setLoading(false)
      setError(null)
      setData(null)
      return
    }

    // Focus close button for keyboard accessibility
    closeButtonRef.current?.focus()

    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', handleKeyDown)

    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [open, onClose])

  useEffect(() => {
    if (open && target && !authLoading && isAuthenticated) {
      runExplain(includeRepoContext)
    }
    return () => {
      if (abortRef.current) abortRef.current.abort()
    }
    // Intentionally trigger when target or auth status changes while open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, target?.owner, target?.repo, target?.issue_number, authLoading, isAuthenticated])

  if (!open || !target) return null

  const errorMeta = error ? getErrorMeta(error) : null
  const ErrorIcon = errorMeta?.icon || AlertCircle
  const returnTo = `${location.pathname}${location.search}`

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="mentor-drawer-title"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/75 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Slide-over panel */}
      <aside className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-white/[0.1] bg-[#0b0b0e] shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-white/[0.08] px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-emerald-400">
              <Sparkles className="h-4 w-4 shrink-0" />
              <span className="text-xs font-mono uppercase tracking-wider">
                AI Issue Mentor
              </span>
            </div>
            <h2
              id="mentor-drawer-title"
              className="mt-1 text-base font-semibold text-zinc-100 truncate font-mono"
            >
              {target.owner}/{target.repo}#{target.issue_number}
            </h2>
          </div>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-white/10 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100 transition-colors cursor-pointer"
            aria-label="Close AI Issue Mentor"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto px-5 py-5 sm:px-6 sm:py-6">
          {authLoading ? (
            <div className="flex items-center gap-3 text-sm text-zinc-400 py-10">
              <span className="h-4 w-4 rounded-full border-2 border-zinc-700 border-t-emerald-400 animate-spin" />
              Checking session…
            </div>
          ) : !isAuthenticated || errorMeta?.needsAuth ? (
            <div className="rounded-2xl border border-emerald-500/25 bg-emerald-500/[0.06] p-6 text-center">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
                <LogIn className="h-5 w-5" />
              </div>
              <h3 className="mt-4 text-base font-semibold text-zinc-100">
                Sign in to use AI Issue Mentor
              </h3>
              <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400 leading-relaxed">
                Public GitHub browsing stays open to everyone. Sign in to generate a
                beginner-friendly mentoring breakdown for this issue.
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-2.5">
                <Button variant="primary" size="md" to="/login" state={{ from: returnTo }}>
                  Sign In
                </Button>
                <Button variant="secondary" size="md" to="/signup" state={{ from: returnTo }}>
                  Create Account
                </Button>
              </div>
            </div>
          ) : loading ? (
            <div className="space-y-4" role="status" aria-live="polite">
              <div className="flex items-center gap-2.5 text-sm text-zinc-300">
                <span className="h-4 w-4 rounded-full border-2 border-zinc-700 border-t-emerald-400 animate-spin" />
                <span>
                  Fetching authoritative issue data from GitHub and preparing mentor guidance…
                </span>
              </div>
              <div className="space-y-3">
                {[1, 2, 3].map((n) => (
                  <div
                    key={n}
                    className="rounded-xl border border-white/[0.07] bg-[#0f0f12] p-5 animate-pulse"
                  >
                    <div className="h-3.5 w-36 rounded bg-zinc-800" />
                    <div className="mt-3 h-4 w-full rounded bg-zinc-800/70" />
                    <div className="mt-2 h-4 w-5/6 rounded bg-zinc-800/50" />
                    <div className="mt-2 h-4 w-2/3 rounded bg-zinc-800/40" />
                  </div>
                ))}
              </div>
            </div>
          ) : error ? (
            <div
              role="alert"
              className="rounded-2xl border border-red-500/25 bg-red-500/[0.07] p-6"
            >
              <div className="flex items-start gap-3">
                <ErrorIcon className="h-5 w-5 shrink-0 mt-0.5 text-red-400" />
                <div className="min-w-0 flex-1">
                  <h3 className="text-sm font-semibold text-red-200">
                    {errorMeta.title}
                  </h3>
                  <p className="mt-1.5 text-xs sm:text-sm text-red-200/85 leading-relaxed">
                    {errorMeta.detail}
                  </p>
                  {errorMeta.canRetry && (
                    <div className="mt-4 flex flex-wrap items-center gap-3">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => runExplain(includeRepoContext)}
                      >
                        <RotateCw className="h-3.5 w-3.5" />
                        Retry
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          ) : data ? (
            <MentorReport data={data} />
          ) : null}
        </div>

        {/* Footer controls */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.08] bg-[#09090b] px-5 py-3.5 sm:px-6">
          <label className="inline-flex items-center gap-2 text-xs text-zinc-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeRepoContext}
              onChange={(e) => setIncludeRepoContext(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-white/20 bg-zinc-900 text-emerald-500 accent-emerald-500"
            />
            <span>Include public repo context</span>
          </label>

          <div className="flex items-center gap-2">
            {isAuthenticated && !loading && data && (
              <>
                <Button
                  variant="primary"
                  size="sm"
                  to={`/suggestions?owner=${encodeURIComponent(target.owner)}&repo=${encodeURIComponent(target.repo)}&issue=${encodeURIComponent(target.issue_number)}`}
                  onClick={onClose}
                >
                  <FileCode2 className="h-3.5 w-3.5" />
                  Suggest Code
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => runExplain(includeRepoContext)}
                >
                  <RotateCw className="h-3.5 w-3.5" />
                  Refresh
                </Button>
              </>
            )}
            <Button variant="secondary" size="sm" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      </aside>
    </div>
  )
}
