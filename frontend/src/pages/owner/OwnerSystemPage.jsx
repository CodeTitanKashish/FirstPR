import { useEffect, useState, useCallback } from 'react'
import { Activity, Database, CheckCircle2, AlertCircle, RotateCw } from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import { fetchOwnerOverview, fetchServiceHealth, fetchServiceReadiness } from '../../services/api'

export default function OwnerSystemPage() {
  const [health, setHealth] = useState(null)
  const [ready, setReady] = useState(null)
  const [overview, setOverview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const [h, r, ov] = await Promise.all([
        fetchServiceHealth({ signal }),
        fetchServiceReadiness({ signal }),
        fetchOwnerOverview({ signal }),
      ])
      setHealth(h)
      setReady(r)
      setOverview(ov)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to fetch system status.')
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
      title="System Health & Configuration"
      subtitle="Live API liveness, database readiness, and non-secret runtime configuration."
    >
      <div className="mb-6 flex justify-end">
        <Button variant="secondary" size="sm" onClick={() => load()} disabled={loading}>
          <RotateCw className="h-3.5 w-3.5" />
          Refresh Status
        </Button>
      </div>

      {error && (
        <div role="alert" className="mb-6 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-center gap-2 text-sm text-red-200">
          <AlertCircle className="h-4 w-4 text-red-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="h-44 rounded-2xl border border-white/[0.07] bg-[#0f0f12] animate-pulse" />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-sm font-semibold text-zinc-100">
                  <Activity className="h-4 w-4 text-emerald-400" />
                  API Liveness (/health)
                </span>
                <span className="inline-flex items-center gap-1 text-xs font-mono text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {health?.status || 'unknown'}
                </span>
              </div>
            </div>

            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-2 text-sm font-semibold text-zinc-100">
                  <Database className="h-4 w-4 text-emerald-400" />
                  Database Readiness (/ready)
                </span>
                <span className="inline-flex items-center gap-1 text-xs font-mono text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {ready?.database || 'unknown'}
                </span>
              </div>
            </div>
          </div>

          {overview && (
            <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6">
              <h2 className="text-sm font-semibold text-zinc-100 mb-4">Non-Secret Runtime Flags</h2>
              <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
                <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
                  <dt className="text-[11px] font-mono uppercase text-zinc-500">APP_ENV</dt>
                  <dd className="mt-1 font-mono text-zinc-100">{overview.app_env}</dd>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
                  <dt className="text-[11px] font-mono uppercase text-zinc-500">EMAIL_PROVIDER</dt>
                  <dd className="mt-1 font-mono text-zinc-100">{overview.email_provider}</dd>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
                  <dt className="text-[11px] font-mono uppercase text-zinc-500">AI_MENTOR_ENABLED</dt>
                  <dd className={`mt-1 font-mono ${overview.ai_mentor_enabled ? 'text-emerald-400' : 'text-amber-300'}`}>
                    {String(overview.ai_mentor_enabled)}
                  </dd>
                </div>
              </dl>
              <p className="mt-4 text-xs text-zinc-500">
                Secrets, credentials, connection strings, and API keys are never returned by backend APIs.
              </p>
            </div>
          )}
        </div>
      )}
    </OwnerLayout>
  )
}
