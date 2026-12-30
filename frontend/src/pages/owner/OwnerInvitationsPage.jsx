import { useEffect, useState, useCallback } from 'react'
import { Ticket, Plus, Copy, Check, Ban, RotateCw, AlertCircle, CheckCircle2 } from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import EmptyState from '../../components/EmptyState'
import {
  fetchOwnerInvitations,
  createOwnerInvitation,
  revokeOwnerInvitation,
} from '../../services/api'

const STATUS_STYLES = {
  active: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  expired: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  exhausted: 'border-zinc-500/30 bg-zinc-500/10 text-zinc-300',
  revoked: 'border-red-500/30 bg-red-500/10 text-red-300',
}

function formatDateTime(value) {
  if (!value) return 'Never'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function OwnerInvitationsPage() {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [maxUses, setMaxUses] = useState('1')
  const [expiresLocal, setExpiresLocal] = useState('')
  const [creating, setCreating] = useState(false)
  const [revokingId, setRevokingId] = useState(null)
  const [newCode, setNewCode] = useState(null)
  const [copied, setCopied] = useState(false)

  const load = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchOwnerInvitations({ signal })
      setItems(Array.isArray(res) ? res : [])
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load invitation codes.')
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

  const handleCreate = async (event) => {
    event.preventDefault()
    setError('')
    setNotice('')

    const parsedUses = Number.parseInt(maxUses, 10)
    if (!Number.isInteger(parsedUses) || parsedUses < 1 || parsedUses > 1000) {
      setError('Usage limit must be a whole number between 1 and 1000.')
      return
    }

    let expiresAt = null
    if (expiresLocal.trim()) {
      const dt = new Date(expiresLocal)
      if (Number.isNaN(dt.getTime())) {
        setError('Please enter a valid expiration date and time.')
        return
      }
      expiresAt = dt.toISOString()
    }

    setCreating(true)
    try {
      const created = await createOwnerInvitation({ maxUses: parsedUses, expiresAt })
      setNewCode({ id: created.id, code: created.code })
      setCopied(false)
      setMaxUses('1')
      setExpiresLocal('')
      await load()
    } catch (err) {
      setError(err.message || 'Unable to generate invitation code.')
    } finally {
      setCreating(false)
    }
  }

  const handleRevoke = async (item) => {
    setRevokingId(item.id)
    setError('')
    setNotice('')
    try {
      await revokeOwnerInvitation(item.id)
      setNotice(`Revoked invitation #${item.id}.`)
      setNewCode((prev) => (prev?.id === item.id ? null : prev))
      await load()
    } catch (err) {
      setError(err.message || 'Unable to revoke invitation code.')
    } finally {
      setRevokingId(null)
    }
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(newCode.code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setError('Unable to copy code to clipboard.')
    }
  }

  return (
    <OwnerLayout
      title="Invitation Codes"
      subtitle="Generate, inspect, and revoke beta invitation codes with usage limits and optional expiry."
    >
      <form
        onSubmit={handleCreate}
        className="mb-6 rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 flex flex-col md:flex-row md:items-end gap-4"
      >
        <div className="w-full md:w-40">
          <label htmlFor="invite-max-uses" className="block text-xs font-medium text-zinc-300 mb-1.5">
            Usage limit
          </label>
          <input
            id="invite-max-uses"
            type="number"
            min={1}
            max={1000}
            value={maxUses}
            onChange={(e) => setMaxUses(e.target.value)}
            required
            className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-sm text-zinc-100 focus:border-amber-500/50 focus:outline-none"
          />
        </div>

        <div className="flex-1">
          <label htmlFor="invite-expires-at" className="block text-xs font-medium text-zinc-300 mb-1.5">
            Expiry (optional)
          </label>
          <input
            id="invite-expires-at"
            type="datetime-local"
            value={expiresLocal}
            onChange={(e) => setExpiresLocal(e.target.value)}
            className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-sm text-zinc-100 focus:border-amber-500/50 focus:outline-none"
          />
        </div>

        <div className="flex items-center gap-2">
          <Button type="submit" variant="primary" size="md" disabled={creating}>
            <Plus className="h-4 w-4" />
            {creating ? 'Generating…' : 'Generate Code'}
          </Button>
          <Button type="button" variant="secondary" size="md" onClick={() => load()}>
            <RotateCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </form>

      {notice && (
        <div role="status" className="mb-5 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-3 flex items-center gap-2 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {newCode && (
        <div role="status" className="mb-5 rounded-xl border border-amber-500/30 bg-amber-500/[0.08] px-4 py-3">
          <p className="text-sm text-amber-200">
            Invitation #{newCode.id} created. Copy this code now; it will not be shown again.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <span className="font-mono text-sm text-zinc-100 select-all">{newCode.code}</span>
            <Button type="button" variant="secondary" size="md" onClick={handleCopy}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Copied' : 'Copy'}
            </Button>
            <Button type="button" variant="secondary" size="md" onClick={() => setNewCode(null)}>
              Done
            </Button>
          </div>
        </div>
      )}

      {error && (
        <div role="alert" className="mb-5 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-center gap-2 text-sm text-red-200">
          <AlertCircle className="h-4 w-4 text-red-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="h-56 rounded-2xl border border-white/[0.07] bg-[#0f0f12] animate-pulse" />
      ) : items.length === 0 ? (
        <EmptyState
          icon={Ticket}
          title="No invitation codes yet"
          description="Generate your first invitation code above to grant controlled beta access."
        />
      ) : (
        <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-white/[0.07] bg-white/[0.02] text-xs font-mono uppercase tracking-wider text-zinc-400">
                <tr>
                  <th className="px-4 py-3">Invitation</th>
                  <th className="px-4 py-3">Usage</th>
                  <th className="px-4 py-3">Expiry</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {items.map((item) => (
                  <tr key={item.id} className="hover:bg-white/[0.02] transition-colors">
                    <td className="px-4 py-3 font-mono text-xs sm:text-sm text-zinc-100">
                      Invitation #{item.id}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-zinc-300">
                      {item.uses_count} / {item.max_uses}
                    </td>
                    <td className="px-4 py-3 text-xs text-zinc-400">
                      {formatDateTime(item.expires_at)}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-mono uppercase tracking-wider ${
                          STATUS_STYLES[item.status] || STATUS_STYLES.exhausted
                        }`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {item.status === 'revoked' ? (
                        <span className="text-xs text-zinc-500">Revoked</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleRevoke(item)}
                          disabled={revokingId === item.id}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/25 bg-red-500/[0.08] px-2.5 py-1 text-xs font-medium text-red-200 hover:bg-red-500/15 transition-colors disabled:opacity-50 cursor-pointer"
                        >
                          <Ban className="h-3 w-3" />
                          {revokingId === item.id ? 'Revoking…' : 'Revoke'}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </OwnerLayout>
  )
}
