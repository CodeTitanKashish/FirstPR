import { useEffect, useState, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  Users,
  Activity,
  FolderGit2,
  Bookmark,
  FileCode2,
  ShieldCheck,
  GitPullRequest,
  AlertCircle,
  RotateCw,
  ArrowRight,
  CheckCircle2,
} from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import { fetchOwnerOverview } from '../../services/api'

function MetricCard({ label, value, icon: Icon, accent = 'emerald' }) {
  const iconCls =
    accent === 'amber'
      ? 'border-amber-500/25 bg-amber-500/10 text-amber-400'
      : 'border-emerald-500/25 bg-emerald-500/10 text-emerald-400'
  return (
    <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex items-center justify-between gap-4">
      <div>
        <p className="text-xs font-medium uppercase tracking-wider text-zinc-500">{label}</p>
        <p className="mt-2 text-3xl font-semibold font-mono text-zinc-50">{value}</p>
      </div>
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border ${iconCls}`}>
        <Icon className="h-5 w-5" />
      </span>
    </div>
  )
}

export default function OwnerOverviewPage() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchOwnerOverview({ signal })
      setData(res)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load owner overview metrics.')
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  return (
    <OwnerLayout
      title="Platform Overview"
      subtitle="Real-time aggregate metrics and runtime status pulled directly from the FirstPR backend."
    >
      {error && (
        <div
          role="alert"
          className="mb-6 rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 flex items-start justify-between gap-3 text-sm text-red-200"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
            <span>{error}</span>
          </div>
          <Button variant="secondary" size="sm" onClick={() => load()}>
            <RotateCw className="h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <div key={n} className="h-28 rounded-2xl border border-white/[0.06] bg-[#0f0f12] animate-pulse" />
          ))}
        </div>
      ) : data ? (
        <div className="space-y-8">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <MetricCard label="Total Users" value={data.total_users} icon={Users} />
            <MetricCard label="Verified Users" value={data.verified_users} icon={CheckCircle2} />
            <MetricCard label="Active Sessions" value={data.active_sessions} icon={Activity} accent="amber" />
            <MetricCard label="Saved Repositories" value={data.saved_repositories} icon={FolderGit2} />
            <MetricCard label="Bookmarked Issues" value={data.bookmarked_issues} icon={Bookmark} />
            <MetricCard label="Code Suggestions" value={data.code_suggestions} icon={FileCode2} />
            <MetricCard label="Contribution Preps" value={data.contribution_preparations} icon={ShieldCheck} />
            <MetricCard label="PR Packages" value={data.pr_preparations} icon={GitPullRequest} />
            <MetricCard label="Suggestion Sessions" value={data.suggestion_sessions} icon={FileCode2} accent="amber" />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5">
              <p className="text-xs font-mono uppercase tracking-wider text-zinc-500">Environment</p>
              <p className="mt-2 text-base font-semibold font-mono text-zinc-100 uppercase">
                {data.app_env}
              </p>
            </div>
            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5">
              <p className="text-xs font-mono uppercase tracking-wider text-zinc-500">AI Mentor</p>
              <p
                className={`mt-2 text-base font-semibold font-mono ${
                  data.ai_mentor_enabled ? 'text-emerald-400' : 'text-amber-300'
                }`}
              >
                {data.ai_mentor_enabled ? 'Enabled' : 'Safely Disabled'}
              </p>
            </div>
            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5">
              <p className="text-xs font-mono uppercase tracking-wider text-zinc-500">Email Provider</p>
              <p className="mt-2 text-base font-semibold font-mono text-zinc-100 uppercase">
                {data.email_provider}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Link
              to="/owner/users"
              className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 hover:border-amber-500/35 transition-colors flex items-center justify-between"
            >
              <span className="text-sm font-semibold text-zinc-100">Manage User Sessions</span>
              <ArrowRight className="h-4 w-4 text-amber-400" />
            </Link>
            <Link
              to="/owner/audit"
              className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 hover:border-amber-500/35 transition-colors flex items-center justify-between"
            >
              <span className="text-sm font-semibold text-zinc-100">Inspect Audit Logs</span>
              <ArrowRight className="h-4 w-4 text-amber-400" />
            </Link>
            <Link
              to="/owner/system"
              className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 hover:border-amber-500/35 transition-colors flex items-center justify-between"
            >
              <span className="text-sm font-semibold text-zinc-100">Check System Health</span>
              <ArrowRight className="h-4 w-4 text-amber-400" />
            </Link>
          </div>
        </div>
      ) : null}
    </OwnerLayout>
  )
}
