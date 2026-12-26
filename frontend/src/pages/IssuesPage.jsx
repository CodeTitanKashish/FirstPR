import { useState, useEffect, useCallback } from 'react'
import { useSearchParams, useLocation, useNavigate, Link } from 'react-router-dom'
import {
  Search,
  AlertCircle,
  CircleDot,
  Filter,
  Inbox,
  LogIn,
  CheckCircle2,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import IssueCard from '../components/IssueCard'
import LoadingState from '../components/LoadingState'
import EmptyState from '../components/EmptyState'
import MentorDrawer from '../components/MentorDrawer'
import { useAuth } from '../context/AuthContext'
import {
  fetchRepositoryIssues,
  parseRepoInput,
  fetchBookmarkedIssues,
  bookmarkIssue,
  deleteBookmarkedIssue,
} from '../services/api'

const EXAMPLE_SLUGS = ['microsoft/vscode', 'pallets/flask', 'tiangolo/fastapi']

export default function IssuesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const urlRepo = searchParams.get('repo') || ''
  const urlLabel = searchParams.get('label') || ''
  const urlBeginnerParam = searchParams.get('beginner_friendly')
  const urlBeginner = urlBeginnerParam === null ? true : urlBeginnerParam === 'true'
  const parsedPerPage = Number(searchParams.get('per_page'))
  const urlPerPage = [5, 10, 20, 30].includes(parsedPerPage) ? parsedPerPage : 10
  const { isAuthenticated } = useAuth()

  const [repoInput, setRepoInput] = useState(urlRepo)
  const [labelFilter, setLabelFilter] = useState(urlLabel)
  const [beginnerFriendly, setBeginnerFriendly] = useState(urlBeginner)
  const [perPage, setPerPage] = useState(urlPerPage)

  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const [bookmarks, setBookmarks] = useState([])
  const [bookmarkingKey, setBookmarkingKey] = useState(null)
  const [bookmarkFeedback, setBookmarkFeedback] = useState(null)
  const [showSignInPrompt, setShowSignInPrompt] = useState(false)
  const [mentorTarget, setMentorTarget] = useState(null)

  const loadBookmarks = useCallback(async (signal) => {
    if (!isAuthenticated) {
      setBookmarks([])
      return
    }
    try {
      const list = await fetchBookmarkedIssues({ signal })
      setBookmarks(list)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setBookmarks([])
      }
    }
  }, [isAuthenticated])

  useEffect(() => {
    const controller = new AbortController()
    loadBookmarks(controller.signal)
    const handleAskMentor = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    setMentorTarget({ owner, repo, issue_number: issue.number })
  }

  const handleSuggestCode = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    navigate(
      `/suggestions?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}&issue=${encodeURIComponent(issue.number)}`
    )
  }

  return () => controller.abort()
  }, [loadBookmarks])

  const runSearch = useCallback(async (rawRepo, options, signal) => {
    const parsed = parseRepoInput(rawRepo)
    if (!parsed) {
      setError('Please enter a valid repository in owner/repo format (for example: microsoft/vscode).')
      setResult(null)
      return
    }

    setLoading(true)
    setError('')
    setBookmarkFeedback(null)
    setShowSignInPrompt(false)
    try {
      const data = await fetchRepositoryIssues(parsed.owner, parsed.repo, { ...options, signal })
      setResult(data)
    } catch (err) {
      if (err?.name === 'AbortError') return
      setResult(null)
      setError(err.message || 'Could not retrieve issues for this repository.')
    } finally {
      if (!signal?.aborted) {
        setLoading(false)
      }
    }
  }, [])

  // Keep form filters and displayed issues synchronized with URL params (refresh, Back/Forward).
  useEffect(() => {
    setRepoInput(urlRepo)
    setLabelFilter(urlLabel)
    setBeginnerFriendly(urlBeginner)
    setPerPage(urlPerPage)

    if (!urlRepo) {
      setResult(null)
      setError('')
      setBookmarkFeedback(null)
      setShowSignInPrompt(false)
      setLoading(false)
      return
    }

    const controller = new AbortController()
    runSearch(
      urlRepo,
      {
        label: urlLabel,
        perPage: urlPerPage,
        beginnerFriendly: urlBeginner,
      },
      controller.signal
    )
    const handleAskMentor = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    setMentorTarget({ owner, repo, issue_number: issue.number })
  }

  const handleSuggestCode = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    navigate(
      `/suggestions?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}&issue=${encodeURIComponent(issue.number)}`
    )
  }

  return () => controller.abort()
  }, [urlRepo, urlLabel, urlBeginner, urlPerPage, runSearch])

  const handleSubmit = (event) => {
    event.preventDefault()
    const trimmed = repoInput.trim()
    if (!trimmed) {
      setError('Enter a repository like owner/repo to discover open issues.')
      return
    }
    const cleanLabel = labelFilter.trim()
    const nextParams = {
      repo: trimmed,
      beginner_friendly: String(beginnerFriendly),
      per_page: String(perPage),
    }
    if (cleanLabel) {
      nextParams.label = cleanLabel
    }

    const isSameSearch =
      trimmed === urlRepo &&
      cleanLabel === urlLabel &&
      beginnerFriendly === urlBeginner &&
      perPage === urlPerPage

    if (isSameSearch) {
      runSearch(trimmed, {
        label: cleanLabel,
        perPage,
        beginnerFriendly,
      })
    } else {
      setSearchParams(nextParams)
    }
  }

  const findBookmarkMatch = (repositorySlug, issueNumber) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return null
    const handleAskMentor = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    setMentorTarget({ owner, repo, issue_number: issue.number })
  }

  const handleSuggestCode = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    navigate(
      `/suggestions?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}&issue=${encodeURIComponent(issue.number)}`
    )
  }

  return (
      bookmarks.find(
        (item) =>
          item.owner.toLowerCase() === owner.toLowerCase() &&
          item.repo.toLowerCase() === repo.toLowerCase() &&
          item.issue_number === issueNumber
      ) || null
    )
  }

  const handleToggleBookmark = async (issue, existingEntry, descriptionPreview) => {
    setBookmarkFeedback(null)
    if (!isAuthenticated) {
      setShowSignInPrompt(true)
      return
    }

    const [owner, repo] = (result?.repository || '').split('/')
    if (!owner || !repo) return

    const key = `${owner}/${repo}#${issue.number}`
    setBookmarkingKey(key)
    try {
      if (existingEntry) {
        await deleteBookmarkedIssue(existingEntry.id)
        setBookmarks((prev) => prev.filter((item) => item.id !== existingEntry.id))
        setBookmarkFeedback({
          type: 'success',
          message: `Removed bookmark for #${issue.number} in ${owner}/${repo}.`,
        })
      } else {
        const created = await bookmarkIssue({
          owner,
          repo,
          issue_number: issue.number,
          title: issue.title,
          html_url: issue.html_url,
          description_preview: descriptionPreview,
          labels: issue.labels || [],
        })
        setBookmarks((prev) => [created, ...prev])
        setBookmarkFeedback({
          type: 'success',
          message: `Bookmarked #${issue.number} in ${owner}/${repo}.`,
        })
      }
    } catch (err) {
      if (err?.status === 401) {
        setShowSignInPrompt(true)
        setBookmarkFeedback(null)
      } else {
        setBookmarkFeedback({
          type: 'error',
          message: err.message || 'Could not update bookmarks.',
        })
      }
    } finally {
      setBookmarkingKey(null)
    }
  }

  const handleAskMentor = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    setMentorTarget({ owner, repo, issue_number: issue.number })
  }

  const handleSuggestCode = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    navigate(
      `/suggestions?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}&issue=${encodeURIComponent(issue.number)}`
    )
  }

  return (
    <AppLayout
      eyebrow="Public Issue Discovery"
      title="Issue Discovery"
      subtitle="Browse open issues from public GitHub repositories with beginner-friendly filtering. Pull requests are automatically excluded."
    >
      {/* Search + filter controls */}
      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-white/[0.08] bg-[#0f0f12] p-4 sm:p-5 space-y-4"
      >
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-500" />
            <input
              type="text"
              value={repoInput}
              onChange={(e) => setRepoInput(e.target.value)}
              placeholder="e.g. microsoft/vscode"
              className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] pl-10 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              aria-label="GitHub repository slug"
            />
          </div>
          <Button type="submit" variant="primary" size="md" disabled={loading}>
            {loading ? 'Loading…' : 'Find Issues'}
          </Button>
        </div>

        {/* Filter bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-white/[0.06]">
          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={beginnerFriendly}
                onChange={(e) => setBeginnerFriendly(e.target.checked)}
                className="h-4 w-4 rounded border-white/20 bg-zinc-900 text-emerald-500 accent-emerald-500"
              />
              <span>
                Filter <code className="text-emerald-300">good first issue</code>
              </span>
            </label>

            <div className="inline-flex items-center gap-1.5">
              <Filter className="h-3.5 w-3.5 text-zinc-500" />
              <input
                type="text"
                value={labelFilter}
                onChange={(e) => setLabelFilter(e.target.value)}
                placeholder="Custom label (optional)"
                className="h-8 w-44 rounded-md border border-white/[0.09] bg-[#09090b] px-2.5 text-xs text-zinc-200 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
                aria-label="Optional label filter"
              />
            </div>

            <select
              value={perPage}
              onChange={(e) => setPerPage(Number(e.target.value))}
              className="h-8 rounded-md border border-white/[0.09] bg-[#09090b] px-2.5 text-xs text-zinc-200 focus:border-emerald-500/40 focus:outline-none"
              aria-label="Maximum issues to return"
            >
              <option value={5}>Show 5</option>
              <option value={10}>Show 10</option>
              <option value={20}>Show 20</option>
              <option value={30}>Show 30</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
            <span>Examples:</span>
            {EXAMPLE_SLUGS.map((slug) => (
              <button
                key={slug}
                type="button"
                onClick={() => setRepoInput(slug)}
                className="rounded-md border border-white/[0.07] bg-white/[0.02] px-2 py-0.5 font-mono text-zinc-400 hover:border-emerald-500/30 hover:text-emerald-300 transition-colors cursor-pointer"
              >
                {slug}
              </button>
            ))}
          </div>
        </div>
      </form>

      {/* Sign-in prompt for guests attempting to bookmark */}
      {showSignInPrompt && !isAuthenticated && (
        <div className="mt-4 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.07] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-sm text-emerald-100">
            <LogIn className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
            <div>
              <p className="font-medium">Sign in to bookmark issues</p>
              <p className="text-xs text-emerald-200/80 mt-0.5">
                Anyone can explore open issues. Sign in to save issues to your personal bookmarks list.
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

      {/* Bookmark feedback */}
      {bookmarkFeedback && (
        <div
          role={bookmarkFeedback.type === 'error' ? 'alert' : 'status'}
          className={`mt-4 rounded-xl border px-4 py-3 flex items-center justify-between gap-3 text-sm ${
            bookmarkFeedback.type === 'error'
              ? 'border-red-500/25 bg-red-500/[0.07] text-red-200'
              : 'border-emerald-500/25 bg-emerald-500/[0.07] text-emerald-200'
          }`}
        >
          <span className="inline-flex items-center gap-2">
            {bookmarkFeedback.type === 'error' ? (
              <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
            ) : (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            )}
            <span>{bookmarkFeedback.message}</span>
          </span>
          {bookmarkFeedback.type === 'success' && (
            <Link
              to="/bookmarks"
              className="text-xs font-medium text-emerald-300 hover:text-emerald-200 shrink-0 underline underline-offset-4"
            >
              View bookmarks
            </Link>
          )}
        </div>
      )}

      {/* Results area */}
      <div className="mt-6">
        {loading && <LoadingState label="Discovering open issues via FastAPI…" count={3} />}

        {!loading && error && (
          <div
            role="alert"
            className="rounded-xl border border-red-500/25 bg-red-500/[0.07] p-4 flex items-start gap-3 text-sm text-red-200"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
            <div>
              <p className="font-medium">Unable to load issues</p>
              <p className="mt-1 text-xs text-red-300/90">{error}</p>
            </div>
          </div>
        )}

        {!loading && !error && result && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-400">
              <p>
                Showing{' '}
                <span className="font-mono text-zinc-100">{result.count}</span> open{' '}
                {result.count === 1 ? 'issue' : 'issues'} in{' '}
                <span className="font-mono text-emerald-300">{result.repository}</span>
              </p>
              {result.applied_labels?.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-zinc-500">Filters:</span>
                  {result.applied_labels.map((lbl) => (
                    <span
                      key={lbl}
                      className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300"
                    >
                      {lbl}
                    </span>
                  ))}
                </div>
              )}
            </div>

            {result.issues.length === 0 ? (
              <EmptyState
                icon={Inbox}
                title="No matching open issues found"
                description="This repository has no open issues matching the current filters (remember: pull requests are excluded). Try turning off the label filter or exploring another repository."
              />
            ) : (
              <div className="space-y-3">
                {result.issues.map((issue) => {
                  const key = `${result.repository}#${issue.number}`
                  const handleAskMentor = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    setMentorTarget({ owner, repo, issue_number: issue.number })
  }

  const handleSuggestCode = (issue, repositorySlug) => {
    const [owner, repo] = (repositorySlug || '').split('/')
    if (!owner || !repo) return
    navigate(
      `/suggestions?owner=${encodeURIComponent(owner)}&repo=${encodeURIComponent(repo)}&issue=${encodeURIComponent(issue.number)}`
    )
  }

  return (
                    <IssueCard
                      key={issue.number}
                      issue={issue}
                      repository={result.repository}
                      bookmarkEntry={findBookmarkMatch(result.repository, issue.number)}
                      onToggleBookmark={handleToggleBookmark}
                      bookmarking={bookmarkingKey === key}
                      onAskMentor={handleAskMentor}
                      onSuggestCode={handleSuggestCode}
                    />
                  )
                })}
              </div>
            )}
          </div>
        )}

        {!loading && !error && !result && (
          <EmptyState
            icon={CircleDot}
            title="Discover open issues to contribute to"
            description="Enter a public GitHub repository above and click Find Issues. Connected to GET /api/repositories/{owner}/{repo}/issues."
          />
        )}
      </div>

      <MentorDrawer
        open={Boolean(mentorTarget)}
        target={mentorTarget}
        onClose={() => setMentorTarget(null)}
      />
    </AppLayout>
  )
}
