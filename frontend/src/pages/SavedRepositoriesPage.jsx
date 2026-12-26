import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  FolderGit2,
  Trash2,
  ExternalLink,
  ArrowRight,
  AlertCircle,
  LogIn,
  Clock,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import LoadingState from '../components/LoadingState'
import { useAuth } from '../context/AuthContext'
import {
  fetchSavedRepositories,
  deleteSavedRepository,
} from '../services/api'

export default function SavedRepositoriesPage() {
  const { isAuthenticated, loading: authLoading } = useAuth()
  const [repos, setRepos] = useState([])
  const [loading, setLoading] = useState(false)
  const [removingId, setRemovingId] = useState(null)
  const [error, setError] = useState('')

  const loadRepos = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const data = await fetchSavedRepositories({ signal })
      setRepos(data)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load saved repositories.')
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
      loadRepos(controller.signal)
      return () => controller.abort()
    } else if (!authLoading) {
      setRepos([])
    }
  }, [authLoading, isAuthenticated, loadRepos])

  const handleRemove = async (repoId) => {
    setRemovingId(repoId)
    setError('')
    try {
      await deleteSavedRepository(repoId)
      setRepos((prev) => prev.filter((item) => item.id !== repoId))
    } catch (err) {
      setError(err.message || 'Could not remove repository.')
    } finally {
      setRemovingId(null)
    }
  }

  return (
    <AppLayout
      eyebrow="Personal Workspace"
      title="Saved Repositories"
      subtitle="Repositories you have saved to revisit, study, and contribute to."
    >
      {authLoading || loading ? (
        <LoadingState label="Loading your saved repositories…" count={2} />
      ) : !isAuthenticated ? (
        <EmptyState
          icon={LogIn}
          title="Sign in to view your saved repositories"
          description="Public repository exploration is open to everyone. Create an account or sign in to save repositories to your personal workspace."
          action={
            <div className="flex flex-wrap justify-center gap-2.5">
              <Button variant="primary" size="md" to="/login" state={{ from: '/saved' }}>
                Sign In
              </Button>
              <Button variant="secondary" size="md" to="/signup" state={{ from: '/saved' }}>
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

          {repos.length === 0 ? (
            <EmptyState
              icon={FolderGit2}
              title="No saved repositories yet"
              description="Search for a public GitHub repository in Explorer and click Save Repository to keep it here."
              action={
                <Button variant="primary" size="md" to="/explore">
                  Explore Repositories
                  <ArrowRight className="h-4 w-4" />
                </Button>
              }
            />
          ) : (
            <div className="space-y-3">
              {repos.map((item) => {
                const slug = `${item.owner}/${item.repo}`
                return (
                  <article
                    key={item.id}
                    className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:border-white/[0.15] transition-colors"
                  >
                    <div className="min-w-0 flex-1">
                      <Link
                        to={`/explore?repo=${encodeURIComponent(slug)}`}
                        className="text-base font-semibold font-mono text-zinc-100 hover:text-emerald-300 transition-colors truncate block"
                      >
                        {slug}
                      </Link>
                      <p className="mt-1.5 text-sm text-zinc-400 leading-relaxed">
                        {item.description || 'No description saved.'}
                      </p>
                      <p className="mt-2 inline-flex items-center gap-1.5 text-[11px] text-zinc-500">
                        <Clock className="h-3 w-3" />
                        Saved {new Date(item.created_at).toLocaleDateString()}
                      </p>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Button
                        variant="primary"
                        size="sm"
                        to={`/issues?repo=${encodeURIComponent(slug)}`}
                      >
                        Issues
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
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
                  </article>
                )
              })}
            </div>
          )}
        </div>
      )}
    </AppLayout>
  )
}
