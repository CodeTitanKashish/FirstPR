import { useState, useEffect, useCallback } from 'react'
import { useSearchParams, useLocation, Link } from 'react-router-dom'
import { Search, AlertCircle, Compass, LogIn, CheckCircle2 } from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import RepositoryCard from '../components/RepositoryCard'
import LoadingState from '../components/LoadingState'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import {
  fetchRepository,
  parseRepoInput,
  saveRecentRepo,
  fetchSavedRepositories,
  saveRepository,
  deleteSavedRepository,
} from '../services/api'

const EXAMPLE_SLUGS = ['tiangolo/fastapi', 'microsoft/vscode', 'pallets/flask']

export default function ExplorePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const urlRepo = searchParams.get('repo') || ''
  const { isAuthenticated } = useAuth()

  const [query, setQuery] = useState(urlRepo)
  const [repository, setRepository] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [savedRepos, setSavedRepos] = useState([])
  const [saving, setSaving] = useState(false)
  const [saveFeedback, setSaveFeedback] = useState(null)
  const [showSignInPrompt, setShowSignInPrompt] = useState(false)

  const loadSavedRepos = useCallback(async (signal) => {
    if (!isAuthenticated) {
      setSavedRepos([])
      return
    }
    try {
      const list = await fetchSavedRepositories({ signal })
      setSavedRepos(list)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setSavedRepos([])
      }
    }
  }, [isAuthenticated])

  useEffect(() => {
    const controller = new AbortController()
    loadSavedRepos(controller.signal)
    return () => controller.abort()
  }, [loadSavedRepos])

  const runSearch = useCallback(async (rawInput, signal) => {
    const parsed = parseRepoInput(rawInput)
    if (!parsed) {
      setError('Please enter a valid GitHub repository in owner/repo format (for example: tiangolo/fastapi).')
      setRepository(null)
      return
    }

    setLoading(true)
    setError('')
    setSaveFeedback(null)
    setShowSignInPrompt(false)
    try {
      const data = await fetchRepository(parsed.owner, parsed.repo, { signal })
      setRepository(data)
      saveRecentRepo(data)
    } catch (err) {
      if (err?.name === 'AbortError') return
      setRepository(null)
      setError(err.message || 'Could not retrieve repository details.')
    } finally {
      if (!signal?.aborted) {
        setLoading(false)
      }
    }
  }, [])

  // Keep input and fetched repository synchronized with URL query changes (refresh, Back/Forward).
  useEffect(() => {
    setQuery(urlRepo)
    if (!urlRepo) {
      setRepository(null)
      setError('')
      setSaveFeedback(null)
      setShowSignInPrompt(false)
      setLoading(false)
      return
    }
    const controller = new AbortController()
    runSearch(urlRepo, controller.signal)
    return () => controller.abort()
  }, [urlRepo, runSearch])

  const handleSubmit = (event) => {
    event.preventDefault()
    const trimmed = query.trim()
    if (!trimmed) {
      setError('Enter a repository like owner/repo to begin searching.')
      return
    }
    if (trimmed === urlRepo) {
      runSearch(trimmed)
    } else {
      setSearchParams({ repo: trimmed })
    }
  }

  const findSavedMatch = (repo) => {
    if (!repo) return null
    return (
      savedRepos.find(
        (item) =>
          item.owner.toLowerCase() === repo.owner.toLowerCase() &&
          item.repo.toLowerCase() === repo.name.toLowerCase()
      ) || null
    )
  }

  const handleToggleSave = async (repo, existingEntry) => {
    setSaveFeedback(null)
    if (!isAuthenticated) {
      setShowSignInPrompt(true)
      return
    }

    setSaving(true)
    try {
      if (existingEntry) {
        await deleteSavedRepository(existingEntry.id)
        setSavedRepos((prev) => prev.filter((item) => item.id !== existingEntry.id))
        setSaveFeedback({
          type: 'success',
          message: `Removed ${repo.owner}/${repo.name} from saved repositories.`,
        })
      } else {
        const created = await saveRepository({
          owner: repo.owner,
          repo: repo.name,
          html_url: repo.html_url,
          description: repo.description,
        })
        setSavedRepos((prev) => [created, ...prev])
        setSaveFeedback({
          type: 'success',
          message: `Saved ${repo.owner}/${repo.name} to your workspace.`,
        })
      }
    } catch (err) {
      if (err?.status === 401) {
        setShowSignInPrompt(true)
        setSaveFeedback(null)
      } else {
        setSaveFeedback({
          type: 'error',
          message: err.message || 'Could not update saved repositories.',
        })
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <AppLayout
      eyebrow="Public GitHub Explorer"
      title="Repository Explorer"
      subtitle="Search any public GitHub repository by owner/repo slug or GitHub URL."
    >
      {/* Search box */}
      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-white/[0.08] bg-[#0f0f12] p-4 sm:p-5"
      >
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. tiangolo/fastapi or https://github.com/owner/repo"
              className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] pl-10 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              aria-label="GitHub repository slug"
            />
          </div>
          <Button type="submit" variant="primary" size="md" disabled={loading}>
            {loading ? 'Searching…' : 'Search'}
          </Button>
        </div>

        {/* Example shortcuts fill the input without fabricating data */}
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-zinc-500">
          <span>Try an example:</span>
          {EXAMPLE_SLUGS.map((slug) => (
            <button
              key={slug}
              type="button"
              onClick={() => setQuery(slug)}
              className="rounded-md border border-white/[0.08] bg-white/[0.02] px-2 py-0.5 font-mono text-zinc-300 hover:border-emerald-500/30 hover:text-emerald-300 transition-colors cursor-pointer"
            >
              {slug}
            </button>
          ))}
        </div>
      </form>

      {/* Sign-in prompt for guests trying to save */}
      {showSignInPrompt && !isAuthenticated && (
        <div className="mt-4 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.07] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-sm text-emerald-100">
            <LogIn className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
            <div>
              <p className="font-medium">Sign in to save repositories</p>
              <p className="text-xs text-emerald-200/80 mt-0.5">
                Guest browsing stays open, and an account lets you save repositories to your personal workspace.
              </p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              to="/login"
              state={{ from: `${location.pathname}${location.search}` }}
            >
              Sign In
            </Button>
            <Button
              variant="primary"
              size="sm"
              to="/signup"
              state={{ from: `${location.pathname}${location.search}` }}
            >
              Create Account
            </Button>
          </div>
        </div>
      )}

      {/* Save/remove feedback */}
      {saveFeedback && (
        <div
          role={saveFeedback.type === 'error' ? 'alert' : 'status'}
          className={`mt-4 rounded-xl border px-4 py-3 flex items-center justify-between gap-3 text-sm ${
            saveFeedback.type === 'error'
              ? 'border-red-500/25 bg-red-500/[0.07] text-red-200'
              : 'border-emerald-500/25 bg-emerald-500/[0.07] text-emerald-200'
          }`}
        >
          <span className="inline-flex items-center gap-2">
            {saveFeedback.type === 'error' ? (
              <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
            ) : (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            )}
            <span>{saveFeedback.message}</span>
          </span>
          {saveFeedback.type === 'success' && (
            <Link
              to="/saved"
              className="text-xs font-medium text-emerald-300 hover:text-emerald-200 shrink-0 underline underline-offset-4"
            >
              View saved
            </Link>
          )}
        </div>
      )}

      {/* Results area */}
      <div className="mt-6">
        {loading && <LoadingState label="Fetching repository from GitHub via FastAPI…" count={1} />}

        {!loading && error && (
          <div
            role="alert"
            className="rounded-xl border border-red-500/25 bg-red-500/[0.07] p-4 flex items-start gap-3 text-sm text-red-200"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
            <div>
              <p className="font-medium text-red-200">Unable to load repository</p>
              <p className="mt-1 text-xs text-red-300/90">{error}</p>
            </div>
          </div>
        )}

        {!loading && !error && repository && (
          <RepositoryCard
            repo={repository}
            savedEntry={findSavedMatch(repository)}
            onToggleSave={handleToggleSave}
            saving={saving}
          />
        )}

        {!loading && !error && !repository && (
          <EmptyState
            icon={Compass}
            title="Search for a public GitHub repository"
            description="Enter an owner/repo slug above to load live metadata, languages, and README details from our FastAPI backend (/api/repositories/{owner}/{repo})."
          />
        )}
      </div>
    </AppLayout>
  )
}
