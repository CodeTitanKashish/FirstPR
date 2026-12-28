import { useEffect, useState, useCallback } from 'react'
import { Search, AlertCircle, CheckCircle2, LogOut, RotateCw, Users } from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import EmptyState from '../../components/EmptyState'
import { fetchOwnerUsers, revokeOwnerUserSessions } from '../../services/api'

const PAGE_SIZE = 20

export default function OwnerUsersPage() {
  const [data, setData] = useState({ total: 0, limit: PAGE_SIZE, offset: 0, items: [] })
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [revokingId, setRevokingId] = useState(null)

  const load = useCallback(async (signal) => {
    setLoading(true)
    setError('')
    try {
      const res = await fetchOwnerUsers({ limit: PAGE_SIZE, offset, role, search, signal })
      setData(res)
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message || 'Unable to load user directory.')
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [offset, role, search])

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [load])

  const handleRevoke = async (userId, email) => {
    setRevokingId(userId)
    setNotice('')
    setError('')
    try {
      const res = await revokeOwnerUserSessions(userId)
      setNotice(`Revoked ${res.revoked_sessions} active session(s) for ${email}.`)
      load()
    } catch (err) {
      setError(err.message || 'Failed to revoke user sessions.')
    } finally {
      setRevokingId(null)
    }
  }

  return (
    <OwnerLayout
      title="User Directory"
      subtitle="Read-only account directory with session revocation. Owner promotion, transfer, and deletion are disabled by design."
    >
      <div className="mb-6 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setOffset(0)
              setSearch(e.target.value)
            }}
            placeholder="Search by name or email…"
            className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#0f0f12] pl-9 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/50 focus:outline-none"
          />
        </div>

        <select
          value={role}
          onChange={(e) => {
            setOffset(0)
            setRole(e.target.value)
          }}
          aria-label="Filter by role"
          className="h-10 rounded-lg border border-white/[0.1] bg-[#0f0f12] px-3 text-sm text-zinc-200 focus:border-amber-500/50 focus:outline-none"
        >
          <option value="">All roles</option>
          <option value="user">user</option>
          <option value="admin">admin</option>
          <option value="owner">owner</option>
        </select>

        <Button variant="secondary" size="md" onClick={() => load()}>
          <RotateCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {notice && (
        <div role="status" className="mb-5 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-3 flex items-center gap-2 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          <span>{notice}</span>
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
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No matching users"
          description="Try adjusting your search query or role filter."
        />
      ) : (
        <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-white/[0.07] bg-zinc-900/50 text-[11px] font-mono uppercase tracking-wider text-zinc-400">
                <tr>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Email</th>
                  <th className="px-4 py-3">MFA</th>
                  <th className="px-4 py-3">Sessions</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {data.items.map((u) => (
                  <tr key={u.id} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-3.5">
                      <p className="font-medium text-zinc-100">{u.full_name}</p>
                      <p className="text-xs text-zinc-400 font-mono">{u.email}</p>
                    </td>
                    <td className="px-4 py-3.5">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-mono uppercase ${
                          u.role === 'owner'
                            ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
                            : 'border-white/[0.1] bg-zinc-900 text-zinc-300'
                        }`}
                      >
                        {u.role}
                      </span>
                    </td>
                    <td className="px-4 py-3.5 text-xs">
                      {u.email_verified ? (
                        <span className="text-emerald-400">Verified</span>
                      ) : (
                        <span className="text-zinc-500">Unverified</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 text-xs">
                      {u.mfa_enabled ? (
                        <span className="text-emerald-400">Enabled</span>
                      ) : (
                        <span className="text-zinc-500">Off</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-xs text-zinc-300">
                      {u.active_sessions}
                    </td>
                    <td className="px-4 py-3.5 text-right">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={revokingId === u.id || u.active_sessions === 0}
                        onClick={() => handleRevoke(u.id, u.email)}
                      >
                        <LogOut className="h-3 w-3" />
                        {revokingId === u.id ? 'Revoking…' : 'Revoke Sessions'}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-white/[0.07] px-4 py-3 text-xs text-zinc-400">
            <span>
              Showing {offset + 1}–{Math.min(offset + data.items.length, data.total)} of {data.total}
            </span>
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
                disabled={offset + PAGE_SIZE >= data.total}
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
