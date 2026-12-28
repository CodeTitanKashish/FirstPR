import { useEffect, useState, useCallback } from 'react'
import { AlertCircle, RotateCw, ScrollText } from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import EmptyState from '../../components/EmptyState'
import { fetchOwnerAuditLogs } from '../../services/api'

const PAGE_SIZE = 50

export default function OwnerAuditPage() {
  const [logs, setLogs] = useState([])
  const [actionFilter, setActionFilter] = useState('')
  const [actorFilter, setActorFilter] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchOwnerAuditLogs({
        limit: PAGE_SIZE,
        offset,
        action: actionFilter,
        actorUserId: actorFilter,
        signal,
      })
      setLogs(res)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load audit logs.')
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [offset, actionFilter, actorFilter])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  return (
    <OwnerLayout
      title="Audit Logs"
      subtitle="Immutable append-only security and administration event history."
    >
      <div className="mb-6 flex flex-col sm:flex-row gap-3">
        <input
          type="text"
          value={actionFilter}
          onChange={(e) => {
            setOffset(0)
            setActionFilter(e.target.value)
          }}
          placeholder="Exact action (e.g. owner.user.sessions_revoked)"
          className="h-10 flex-1 rounded-lg border border-white/[0.1] bg-[#0f0f12] px-3.5 text-sm font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/50 focus:outline-none"
        />
        <input
          type="number"
          min="1"
          value={actorFilter}
          onChange={(e) => {
            setOffset(0)
            setActorFilter(e.target.value)
          }}
          placeholder="Actor ID"
          className="h-10 w-full sm:w-32 rounded-lg border border-white/[0.1] bg-[#0f0f12] px-3.5 text-sm font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/50 focus:outline-none"
        />
        <Button variant="secondary" size="md" onClick={() => load()}>
          <RotateCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {error && (
        <div role="alert" className="mb-5 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-center gap-2 text-sm text-red-200">
          <AlertCircle className="h-4 w-4 text-red-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="h-56 rounded-2xl border border-white/[0.07] bg-[#0f0f12] animate-pulse" />
      ) : logs.length === 0 ? (
        <EmptyState
          icon={ScrollText}
          title="No audit events found"
          description="Try clearing the action or actor ID filter."
        />
      ) : (
        <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-white/[0.07] bg-zinc-900/50 font-mono uppercase tracking-wider text-zinc-400">
                <tr>
                  <th className="px-4 py-3">Timestamp</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Target</th>
                  <th className="px-4 py-3">Metadata</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06] font-mono">
                {logs.map((entry) => (
                  <tr key={entry.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3 text-zinc-400 whitespace-nowrap">
                      {new Date(entry.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-amber-300 whitespace-nowrap">
                      {entry.action}
                    </td>
                    <td className="px-4 py-3 text-zinc-300">
                      {entry.actor_user_id ?? '—'}
                    </td>
                    <td className="px-4 py-3 text-zinc-400">
                      {entry.target_type ? `${entry.target_type}:${entry.target_id ?? ''}` : '—'}
                    </td>
                    <td className="px-4 py-3 text-zinc-500 max-w-xs truncate">
                      {entry.metadata_json}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-white/[0.07] px-4 py-3 text-xs text-zinc-400">
            <span>Offset {offset} · {logs.length} row(s)</span>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={logs.length < PAGE_SIZE}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </Button>
            </div>
          </div>
        </div>
      )}
    </OwnerLayout>
  )
}
