import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Bookmark,
  Trash2,
  ExternalLink,
  ArrowRight,
  AlertCircle,
  LogIn,
  CircleDot,
  Clock,
  Sparkles,
  FileCode2,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import LoadingState from '../components/LoadingState'
import MentorDrawer from '../components/MentorDrawer'
import { useAuth } from '../context/AuthContext'
import {
  fetchBookmarkedIssues,
  deleteBookmarkedIssue,
} from '../services/api'

export default function BookmarkedIssuesPage() {
  const { isAuthenticated, loading: authLoading } = useAuth()
  const navigate = useNavigate()
  const [bookmarks, setBookmarks] = useState([])
  const [loading, setLoading] = useState(false)
  const [removingId, setRemovingId] = useState(null)
  const [error, setError] = useState('')
  const [mentorTarget, setMentorTarget] = useState(null)

  const loadBookmarks = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const data = await fetchBookmarkedIssues({ signal })
      setBookmarks(data)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load bookmarked issues.')
      }
    } finally {
      if (!signal?.aborted) {
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      const controller = new AbortController()
      loadBookmarks(controller.signal)
      return () => controller.abort()
    } else if (!authLoading) {
      setBookmarks([])
    }
  }, [authLoading, isAuthenticated, loadBookmarks])

  const handleRemove = async (bookmarkId) => {
    setRemovingId(bookmarkId)
    setError('')
    try {
      await deleteBookmarkedIssue(bookmarkId)
      setBookmarks((prev) => prev.filter((item) => item.id !== bookmarkId))
    } catch (err) {
      setError(err.message || 'Could not remove bookmark.')
    } finally {
      setRemovingId(null)
    }
  }

  return (
    <AppLayout
      eyebrow="Personal Workspace"
      title="Bookmarked Issues"
      subtitle="Open-source issues you have bookmarked to review and work on."
    >
      {authLoading || loading ? (
        <LoadingState label="Loading your bookmarked issues…" count={2} />
      ) : !isAuthenticated ? (
        <EmptyState
          icon={LogIn}
          title="Sign in to view your bookmarked issues"
          description="Issue discovery is open to everyone. Create an account or sign in to bookmark issues and keep track of them here."
          action={
            <div className="flex flex-wrap justify-center gap-2.5">
              <Button variant="primary" size="md" to="/login" state={{ from: '/bookmarks' }}>
                Sign In
              </Button>
              <Button variant="secondary" size="md" to="/signup" state={{ from: '/bookmarks' }}>
                Create Account
              </Button>
            </div>
          }
        />
      ) : (
        <div className="space-y-4">
          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 flex items-start gap-2.5 text-sm text-red-200"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
              <span>{error}</span>
            </div>
          )}

          {bookmarks.length === 0 ? (
            <EmptyState
              icon={Bookmark}
              title="No bookmarked issues yet"
              description="Discover open issues in Issue Discovery and click Bookmark to save promising issues to your personal list."
              action={
                <Button variant="primary" size="md" to="/issues">
                  Discover Issues
                  <ArrowRight className="h-4 w-4" />
                </Button>
              }
            />
          ) : (
            <div className="space-y-3">
              {bookmarks.map((item) => {
                const slug = `${item.owner}/${item.repo}`
                return (
                  <article
                    key={item.id}
                    className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 hover:border-white/[0.15] transition-colors"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 text-xs font-mono text-zinc-500">
                          <span className="inline-flex items-center gap-1 text-emerald-400">
                            <CircleDot className="h-3.5 w-3.5" />
                            #{item.issue_number}
                          </span>
                          <span className="text-zinc-700">·</span>
                          <span className="text-zinc-400">{slug}</span>
                        </div>

                        <h3 className="mt-1.5 text-base font-semibold text-zinc-100 leading-snug">
                          {item.title}
                        </h3>

                        {item.description_preview && (
                          <p className="mt-2 text-sm text-zinc-400 leading-relaxed">
                            {item.description_preview}
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setMentorTarget({
                              owner: item.owner,
                              repo: item.repo,
                              issue_number: item.issue_number,
                            })
                          }
                          className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 hover:text-emerald-200 transition-colors cursor-pointer"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          Ask Mentor
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            navigate(
                              `/suggestions?owner=${encodeURIComponent(item.owner)}&repo=${encodeURIComponent(item.repo)}&issue=${encodeURIComponent(item.issue_number)}`
                            )
                          }
                          className="inline-flex items-center gap-1.5 rounded-md border border-white/10 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 hover:text-white transition-colors cursor-pointer"
                        >
                          <FileCode2 className="h-3.5 w-3.5 text-emerald-400" />
                          Suggest Code
                        </button>
                        {item.html_url && (
                          <Button
                            variant="secondary"
                            size="sm"
                            href={item.html_url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            GitHub
                            <ExternalLink className="h-3.5 w-3.5" />
                          </Button>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => handleRemove(item.id)}
                          disabled={removingId === item.id}
                          className="hover:border-red-500/30 hover:bg-red-500/10 hover:text-red-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          {removingId === item.id ? 'Removing…' : 'Remove'}
                        </Button>
                      </div>
                    </div>

                    <div className="mt-4 pt-3 border-t border-white/[0.06] flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.labels?.length > 0 ? (
                          item.labels.map((label) => {
                            const isBeginner = label.toLowerCase() === 'good first issue'
                            return (
                              <span
                                key={label}
                                className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium border ${
                                  isBeginner
                                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                                    : 'border-white/[0.09] bg-white/[0.03] text-zinc-400'
                                }`}
                              >
                                {label}
                              </span>
                            )
                          })
                        ) : (
                          <span className="text-[11px] text-zinc-500">No labels</span>
                        )}
                      </div>

                      <span className="inline-flex items-center gap-1 text-[11px] text-zinc-500">
                        <Clock className="h-3 w-3" />
                        Bookmarked {new Date(item.created_at).toLocaleDateString()}
                      </span>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </div>
      )}

      <MentorDrawer
        open={Boolean(mentorTarget)}
        target={mentorTarget}
        onClose={() => setMentorTarget(null)}
      />
    </AppLayout>
  )
}
