import { useState, useEffect } from 'react'
import { Link, Navigate } from 'react-router-dom'
import {
  Search,
  CircleDot,
  ArrowRight,
  CheckCircle2,
  Circle,
  Clock,
  FolderGit2,
  Bookmark,
  ExternalLink,
  FileCode2,
  GitPullRequest,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import {
  getChecklistState,
  saveChecklistState,
  fetchSavedRepositories,
  fetchBookmarkedIssues,
} from '../services/api'

const CHECKLIST_ITEMS = [
  {
    id: 'explore-repo',
    title: 'Explore your first public repository',
    description: 'Search an owner/repo slug in Repository Explorer to inspect its stack and README.',
  },
  {
    id: 'filter-issues',
    title: 'Filter for good first issue labels',
    description: 'Use Issue Discovery to find open, beginner-friendly issues (pull requests excluded).',
  },
  {
    id: 'review-guidelines',
    title: 'Read the repository README and issue context',
    description: 'Confirm setup steps and contribution guidelines on GitHub before starting.',
  },
  {
    id: 'prepare-pr',
    title: 'Plan your branch and first pull request',
    description: 'Fork the project, create a focused feature branch, and keep your PR small.',
  },
]

export default function DashboardPage() {
  const { user, isAuthenticated, loading: authLoading } = useAuth()
  const [savedRepos, setSavedRepos] = useState([])
  const [bookmarkedIssues, setBookmarkedIssues] = useState([])
  const [workspaceLoading, setWorkspaceLoading] = useState(false)
  const [workspaceError, setWorkspaceError] = useState('')
  const [checklist, setChecklist] = useState({})

  useEffect(() => {
    setChecklist(getChecklistState())
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    async function loadWorkspace() {
      if (authLoading) return
      if (!isAuthenticated || user?.role === 'owner') {
        setSavedRepos([])
        setBookmarkedIssues([])
        setWorkspaceError('')
        return
      }

      setWorkspaceLoading(true)
      setWorkspaceError('')
      try {
        const [repos, issues] = await Promise.all([
          fetchSavedRepositories({ signal: controller.signal }),
          fetchBookmarkedIssues({ signal: controller.signal }),
        ])
        setSavedRepos(repos)
        setBookmarkedIssues(issues)
      } catch (err) {
        if (err?.name !== 'AbortError') {
          setSavedRepos([])
          setBookmarkedIssues([])
          setWorkspaceError(err.message || 'Unable to load your personal workspace data.')
        }
      } finally {
        if (!controller.signal.aborted) {
          setWorkspaceLoading(false)
        }
      }
    }
    loadWorkspace()
    return () => controller.abort()
  }, [authLoading, isAuthenticated, user?.role])

  if (!authLoading && user?.role === 'owner') {
    return <Navigate to="/owner" replace />
  }

  const toggleItem = (id) => {
    setChecklist((prev) => {
      const next = { ...prev, [id]: !prev[id] }
      saveChecklistState(next)
      return next
    })
  }

  const completedCount = CHECKLIST_ITEMS.filter((item) => checklist[item.id]).length
  const firstName = user?.full_name?.trim().split(/\s+/)[0]
  const recentSavedRepos = savedRepos.slice(0, 4)
  const recentBookmarks = bookmarkedIssues.slice(0, 4)

  return (
    <AppLayout
      eyebrow={isAuthenticated ? 'Signed In · APEX_HAYES' : 'Guest Mode · APEX_HAYES'}
      title={isAuthenticated && firstName ? `Welcome back, ${firstName}` : 'Welcome to FirstPR'}
      subtitle={
        isAuthenticated
          ? 'Track your saved GitHub repositories, bookmarked issues, and open-source progress.'
          : 'You are browsing as a guest. Repository exploration and issue discovery are completely open—sign in anytime to save repositories and bookmark issues.'
      }
    >
      {/* Guest sign-in notice or real database counts */}
      {workspaceError && isAuthenticated && (
        <div
          role="alert"
          className="mb-6 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 text-sm text-red-200"
        >
          {workspaceError}
        </div>
      )}

      {isAuthenticated ? (
        <div className="mb-8 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Link
            to="/saved"
            className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 sm:p-6 flex items-center justify-between gap-4 hover:border-emerald-500/30 transition-colors"
          >
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
                Saved Repositories
              </p>
              <p className="mt-2 text-3xl font-semibold font-mono text-zinc-50">
                {workspaceLoading ? '—' : savedRepos.length}
              </p>
            </div>
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
              <FolderGit2 className="h-5 w-5" />
            </div>
          </Link>

          <Link
            to="/bookmarks"
            className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 sm:p-6 flex items-center justify-between gap-4 hover:border-emerald-500/30 transition-colors"
          >
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">
                Bookmarked Issues
              </p>
              <p className="mt-2 text-3xl font-semibold font-mono text-zinc-50">
                {workspaceLoading ? '—' : bookmarkedIssues.length}
              </p>
            </div>
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-white/[0.1] bg-zinc-900 text-emerald-400">
              <Bookmark className="h-5 w-5" />
            </div>
          </Link>
        </div>
      ) : (
        <div className="mb-8 rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">Guest Access</h2>
            <p className="mt-1 text-xs sm:text-sm text-zinc-400">
              Sign up or sign in to save GitHub repositories and bookmark issues in your personal database-backed workspace.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Button variant="secondary" size="sm" to="/login">
              Sign In
            </Button>
            <Button variant="primary" size="sm" to="/signup">
              Get Started
            </Button>
          </div>
        </div>
      )}

      {/* Entry-point workspace hub cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <Link
          to="/explore"
          className="group rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col justify-between transition-all hover:border-emerald-500/35 hover:bg-[#121216]"
        >
          <div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
              <Search className="h-4.5 w-4.5" />
            </div>
            <h2 className="mt-4 text-base font-semibold tracking-tight text-zinc-100">
              Repository Explorer
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
              Inspect public GitHub repos, languages, stars, and READMEs.
            </p>
          </div>
          <span className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-emerald-400 group-hover:gap-1.5 transition-all">
            Open Explorer <ArrowRight className="h-3.5 w-3.5" />
          </span>
        </Link>

        <Link
          to="/issues"
          className="group rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col justify-between transition-all hover:border-emerald-500/35 hover:bg-[#121216]"
        >
          <div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/[0.1] bg-zinc-900 text-emerald-400">
              <CircleDot className="h-4.5 w-4.5" />
            </div>
            <h2 className="mt-4 text-base font-semibold tracking-tight text-zinc-100">
              Discover Issues
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
              Filter open issues tagged{' '}
              <code className="text-emerald-300 text-[11px]">good first issue</code>.
            </p>
          </div>
          <span className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-emerald-400 group-hover:gap-1.5 transition-all">
            Browse Issues <ArrowRight className="h-3.5 w-3.5" />
          </span>
        </Link>

        <Link
          to="/suggestions"
          className="group rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col justify-between transition-all hover:border-emerald-500/35 hover:bg-[#121216]"
        >
          <div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/[0.1] bg-zinc-900 text-emerald-400">
              <FileCode2 className="h-4.5 w-4.5" />
            </div>
            <h2 className="mt-4 text-base font-semibold tracking-tight text-zinc-100">
              Code Suggestions
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
              Review diffs pinned to commit SHAs with explicit approval.
            </p>
          </div>
          <span className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-emerald-400 group-hover:gap-1.5 transition-all">
            Open Studio <ArrowRight className="h-3.5 w-3.5" />
          </span>
        </Link>

        <Link
          to="/pull-requests"
          className="group rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col justify-between transition-all hover:border-emerald-500/35 hover:bg-[#121216]"
        >
          <div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/[0.1] bg-zinc-900 text-emerald-400">
              <GitPullRequest className="h-4.5 w-4.5" />
            </div>
            <h2 className="mt-4 text-base font-semibold tracking-tight text-zinc-100">
              Pull Requests
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
              Prepare clean branch names, titles, and PR descriptions.
            </p>
          </div>
          <span className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-emerald-400 group-hover:gap-1.5 transition-all">
            Prepare PR <ArrowRight className="h-3.5 w-3.5" />
          </span>
        </Link>
      </div>

      {/* Main grid: Recently saved & bookmarked + Getting started checklist */}
      <div className="mt-10 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8">
        <div className="lg:col-span-7 space-y-8">
          {/* Recently saved repositories */}
          <section className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base sm:text-lg font-semibold tracking-tight text-zinc-100">
                Recently Saved Repositories
              </h2>
              <Link
                to={isAuthenticated ? '/saved' : '/explore'}
                className="text-xs font-medium text-emerald-400 hover:text-emerald-300 transition-colors shrink-0"
              >
                {isAuthenticated ? 'View all →' : 'Explore →'}
              </Link>
            </div>

            {!isAuthenticated ? (
              <EmptyState
                icon={FolderGit2}
                title="Sign in to save repositories"
                description="Create an account or sign in to save public GitHub repositories directly to your workspace."
                action={
                  <Button variant="primary" size="sm" to="/explore">
                    Explore Repositories
                  </Button>
                }
              />
            ) : recentSavedRepos.length === 0 ? (
              <EmptyState
                icon={FolderGit2}
                title="No saved repositories yet"
                description="Repositories you save from Repository Explorer will appear here. All counts come directly from your workspace database."
                action={
                  <Button variant="primary" size="sm" to="/explore">
                    Explore Repositories
                  </Button>
                }
              />
            ) : (
              <div className="space-y-3">
                {recentSavedRepos.map((repo) => {
                  const slug = `${repo.owner}/${repo.repo}`
                  return (
                    <div
                      key={repo.id}
                      className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:border-white/[0.15] transition-colors"
                    >
                      <div className="min-w-0 flex-1">
                        <Link
                          to={`/explore?repo=${encodeURIComponent(slug)}`}
                          className="text-sm font-semibold font-mono text-zinc-100 hover:text-emerald-300 truncate block"
                        >
                          {slug}
                        </Link>
                        <p className="mt-1 text-xs text-zinc-400 truncate">
                          {repo.description || 'No description provided.'}
                        </p>
                        <p className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-zinc-500">
                          <Clock className="h-3 w-3" />
                          Saved {new Date(repo.created_at).toLocaleDateString()}
                        </p>
                      </div>
                      <Button
                        variant="outline"
                        size="sm"
                        to={`/issues?repo=${encodeURIComponent(slug)}`}
                        className="w-full sm:w-auto shrink-0"
                      >
                        Issues
                      </Button>
                    </div>
                  )
                })}
              </div>
            )}
          </section>

          {/* Recently bookmarked issues */}
          <section className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base sm:text-lg font-semibold tracking-tight text-zinc-100">
                Recently Bookmarked Issues
              </h2>
              <Link
                to={isAuthenticated ? '/bookmarks' : '/issues'}
                className="text-xs font-medium text-emerald-400 hover:text-emerald-300 transition-colors shrink-0"
              >
                {isAuthenticated ? 'View all →' : 'Discover →'}
              </Link>
            </div>

            {!isAuthenticated ? (
              <EmptyState
                icon={Bookmark}
                title="Sign in to bookmark issues"
                description="Sign in to keep track of beginner-friendly issues across open-source repositories."
                action={
                  <Button variant="secondary" size="sm" to="/issues">
                    Discover Issues
                  </Button>
                }
              />
            ) : recentBookmarks.length === 0 ? (
              <EmptyState
                icon={Bookmark}
                title="No bookmarked issues yet"
                description="Issues you bookmark in Issue Discovery will appear here for easy follow-up."
                action={
                  <Button variant="secondary" size="sm" to="/issues">
                    Discover Issues
                  </Button>
                }
              />
            ) : (
              <div className="space-y-3">
                {recentBookmarks.map((issue) => (
                  <div
                    key={issue.id}
                    className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:border-white/[0.15] transition-colors"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-mono text-zinc-500">
                        <span className="text-emerald-400">#{issue.issue_number}</span> · {issue.owner}/{issue.repo}
                      </p>
                      <p className="mt-1 text-sm font-semibold text-zinc-100 truncate">
                        {issue.title}
                      </p>
                    </div>
                    {issue.html_url && (
                      <Button
                        variant="outline"
                        size="sm"
                        href={issue.html_url}
                        target="_blank"
                        rel="noreferrer"
                        className="w-full sm:w-auto shrink-0"
                      >
                        GitHub
                        <ExternalLink className="h-3 w-3" />
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Getting started checklist */}
        <section className="lg:col-span-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base sm:text-lg font-semibold tracking-tight text-zinc-100">
              Getting Started
            </h2>
            <span className="inline-flex items-center rounded-full border border-white/[0.09] bg-zinc-900 px-2.5 py-0.5 text-[11px] font-mono text-zinc-300">
              {completedCount} / {CHECKLIST_ITEMS.length} done
            </span>
          </div>

          <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 sm:p-6">
            <div className="mb-4 h-1.5 w-full rounded-full bg-zinc-800 overflow-hidden">
              <div
                className="h-full rounded-full bg-emerald-500 transition-all duration-300"
                style={{ width: `${(completedCount / CHECKLIST_ITEMS.length) * 100}%` }}
              />
            </div>

            <div className="space-y-1.5">
              {CHECKLIST_ITEMS.map((item) => {
                const done = Boolean(checklist[item.id])
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => toggleItem(item.id)}
                    className={`w-full text-left flex items-start gap-3.5 rounded-xl border p-3 transition-colors cursor-pointer ${
                      done
                        ? 'border-emerald-500/15 bg-emerald-500/[0.04]'
                        : 'border-transparent hover:border-white/[0.06] hover:bg-white/[0.03]'
                    }`}
                  >
                    {done ? (
                      <CheckCircle2 className="h-4.5 w-4.5 text-emerald-400 shrink-0 mt-0.5" />
                    ) : (
                      <Circle className="h-4.5 w-4.5 text-zinc-600 shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <p
                        className={`text-sm font-medium ${
                          done ? 'text-zinc-500 line-through' : 'text-zinc-100'
                        }`}
                      >
                        {item.title}
                      </p>
                      <p className="mt-0.5 text-xs leading-relaxed text-zinc-500">
                        {item.description}
                      </p>
                    </div>
                  </button>
                )
              })}
            </div>
          </div>
        </section>
      </div>
    </AppLayout>
  )
}
