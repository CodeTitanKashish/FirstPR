import { useState, useEffect, useCallback, useMemo } from 'react'
import { useSearchParams, useLocation } from 'react-router-dom'
import {
  ShieldCheck,
  ShieldAlert,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  AlertCircle,
  Clock,
  FileCode2,
  Trash2,
  Play,
  LogIn,
  Layers,
  GitCommitHorizontal,
  MinusCircle,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import LoadingState from '../components/LoadingState'
import UnifiedDiffViewer from '../components/UnifiedDiffViewer'
import { useAuth } from '../context/AuthContext'
import {
  deleteContributionPreparation,
  fetchApprovedSuggestions,
  fetchContributionDetail,
  fetchContributionPreparations,
  prepareContribution,
  validateContribution,
} from '../services/api'

const OVERALL_BADGES = {
  prepared: {
    label: 'Prepared',
    className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  },
  prepared_with_warnings: {
    label: 'Prepared with Warnings',
    className: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  },
  blocked: {
    label: 'Blocked',
    className: 'border-red-500/30 bg-red-500/10 text-red-300',
  },
  failed: {
    label: 'Failed',
    className: 'border-red-500/30 bg-red-500/10 text-red-300',
  },
}

const CHECK_BADGES = {
  passed: {
    label: 'Passed',
    icon: CheckCircle2,
    className: 'text-emerald-300',
  },
  failed: {
    label: 'Failed',
    icon: XCircle,
    className: 'text-red-300',
  },
  skipped: {
    label: 'Skipped',
    icon: MinusCircle,
    className: 'text-amber-300',
  },
  unsupported: {
    label: 'Unsupported',
    icon: AlertTriangle,
    className: 'text-amber-300',
  },
  not_run: {
    label: 'Not Run',
    icon: Clock,
    className: 'text-zinc-400',
  },
}

export default function ContributionsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const { isAuthenticated, loading: authLoading } = useAuth()

  const urlPrepId = searchParams.get('prep') || ''

  const [approved, setApproved] = useState([])
  const [approvedLoading, setApprovedLoading] = useState(false)
  const [approvedError, setApprovedError] = useState('')

  const [selectedSessionId, setSelectedSessionId] = useState(null)
  const [selectedSuggestionIds, setSelectedSuggestionIds] = useState([])

  const [preparing, setPreparing] = useState(false)
  const [prepareError, setPrepareError] = useState('')

  const [preparations, setPreparations] = useState([])
  const [prepsLoading, setPrepsLoading] = useState(false)
  const [prepsError, setPrepsError] = useState('')
  const [deleteError, setDeleteError] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)

  const [activePrep, setActivePrep] = useState(null)
  const [activeLoading, setActiveLoading] = useState(false)
  const [activeError, setActiveError] = useState('')

  const [validating, setValidating] = useState(false)
  const [validateError, setValidateError] = useState('')
  const [runProjectTests, setRunProjectTests] = useState(false)
  const [deletingId, setDeletingId] = useState(null)

  const loadWorkspaceLists = useCallback(
    async (signal) => {
      if (!isAuthenticated) {
        setApproved([])
        setPreparations([])
        return
      }
      setApprovedLoading(true)
      setPrepsLoading(true)
      setApprovedError('')
      setPrepsError('')

      const [approvedResult, prepsResult] = await Promise.allSettled([
        fetchApprovedSuggestions({ signal }),
        fetchContributionPreparations({ signal }),
      ])

      if (signal?.aborted) return

      if (approvedResult.status === 'fulfilled') {
        setApproved(approvedResult.value)
      } else if (approvedResult.reason?.name !== 'AbortError') {
        setApprovedError(
          approvedResult.reason?.message || 'Could not load approved suggestions.'
        )
      }

      if (prepsResult.status === 'fulfilled') {
        setPreparations(prepsResult.value)
      } else if (prepsResult.reason?.name !== 'AbortError') {
        setPrepsError(
          prepsResult.reason?.message || 'Could not refresh preparation history.'
        )
      }

      setApprovedLoading(false)
      setPrepsLoading(false)
    },
    [isAuthenticated]
  )

  useEffect(() => {
    if (authLoading) return
    const controller = new AbortController()
    loadWorkspaceLists(controller.signal)
    return () => controller.abort()
  }, [authLoading, loadWorkspaceLists])

  useEffect(() => {
    if (!isAuthenticated || authLoading) return
    if (!urlPrepId) {
      setActivePrep(null)
      setActiveError('')
      return
    }
    const controller = new AbortController()
    setActiveLoading(true)
    setActiveError('')
    fetchContributionDetail(urlPrepId, { signal: controller.signal })
      .then((data) => setActivePrep(data))
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setActivePrep(null)
          setActiveError(err.message || 'Unable to load contribution preparation.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setActiveLoading(false)
      })
    return () => controller.abort()
  }, [urlPrepId, isAuthenticated, authLoading])

  // Group approved suggestions by session for safe single-snapshot preparation.
  const groupedApproved = useMemo(() => {
    const groups = new Map()
    for (const item of approved) {
      if (!groups.has(item.session_id)) {
        groups.set(item.session_id, {
          session_id: item.session_id,
          repository: item.repository,
          issue_number: item.issue_number,
          issue_title: item.issue_title,
          base_ref: item.base_ref,
          base_commit_sha: item.base_commit_sha,
          items: [],
        })
      }
      groups.get(item.session_id).items.push(item)
    }
    return Array.from(groups.values())
  }, [approved])

  const toggleSuggestion = (sessionId, suggestionId) => {
    setPrepareError('')
    if (selectedSessionId !== sessionId) {
      setSelectedSessionId(sessionId)
      setSelectedSuggestionIds([suggestionId])
      return
    }
    setSelectedSuggestionIds((prev) =>
      prev.includes(suggestionId)
        ? prev.filter((id) => id !== suggestionId)
        : [...prev, suggestionId]
    )
  }

  const handlePrepare = async () => {
    if (!selectedSessionId || selectedSuggestionIds.length === 0 || preparing) return
    setPreparing(true)
    setPrepareError('')
    try {
      const created = await prepareContribution({
        session_id: selectedSessionId,
        suggestion_ids: selectedSuggestionIds,
      })
      setActivePrep(created)
      setSelectedSuggestionIds([])
      setSearchParams({ prep: String(created.id) })
      loadWorkspaceLists()
    } catch (err) {
      setPrepareError(
        err?.message || 'Contribution preparation was blocked or failed.'
      )
    } finally {
      setPreparing(false)
    }
  }

  const handleRevalidate = async () => {
    if (!activePrep || validating) return
    setValidating(true)
    setValidateError('')
    try {
      const updated = await validateContribution(activePrep.id, {
        run_project_tests: runProjectTests,
      })
      setActivePrep(updated)
      loadWorkspaceLists()
    } catch (err) {
      setValidateError(err?.message || 'Could not re-run validation checks.')
    } finally {
      setValidating(false)
    }
  }

  const handleDeletePrep = async (prepId) => {
    setDeletingId(prepId)
    setDeleteError('')
    try {
      await deleteContributionPreparation(prepId)
      setConfirmDeleteId(null)
      setPreparations((prev) => prev.filter((p) => p.id !== prepId))
      if (activePrep?.id === prepId) {
        setActivePrep(null)
        setSearchParams({})
      }
    } catch (err) {
      setDeleteError(err?.message || 'Could not delete contribution preparation.')
    } finally {
      setDeletingId(null)
    }
  }

  const returnTo = `${location.pathname}${location.search}`

  return (
    <AppLayout
      eyebrow="Contributions"
      title="Contributions"
      subtitle="Verify approved code suggestions, stage changes in an isolated workspace, run validation checks, and review your final contribution report."
    >
      <div className="mb-6 rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] px-4 py-3 flex items-start gap-2.5 text-xs sm:text-sm text-emerald-100">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
        <p>
          <strong>Isolated local preparation only.</strong> Original target repositories are
          never modified, and no Git commits, branches, pushes, or pull requests are created.
        </p>
      </div>

      {authLoading ? (
        <LoadingState label="Checking session…" count={2} />
      ) : !isAuthenticated ? (
        <EmptyState
          icon={LogIn}
          title="Sign in to prepare contributions"
          description="Only authenticated users can verify approved suggestions, stage isolated workspaces, and review validation reports."
          action={
            <div className="flex flex-wrap justify-center gap-2.5">
              <Button variant="primary" size="md" to="/login" state={{ from: returnTo }}>
                Sign In
              </Button>
              <Button variant="secondary" size="md" to="/signup" state={{ from: returnTo }}>
                Create Account
              </Button>
            </div>
          }
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8">
          <div className="lg:col-span-8 space-y-6">
            {/* Approved suggestions selector */}
            <section className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-zinc-100">
                  1. Select Approved Suggestions
                </h2>
                <span className="text-[11px] font-mono text-zinc-500">
                  Explicitly approved only
                </span>
              </div>

              {approvedError && (
                <div
                  role="alert"
                  className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200 flex items-start gap-2"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-red-400" />
                  <span>{approvedError}</span>
                </div>
              )}

              {approvedLoading ? (
                <LoadingState label="Loading approved suggestions…" count={1} />
              ) : groupedApproved.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/[0.1] bg-[#09090b] p-5 text-center space-y-2">
                  <Layers className="h-5 w-5 mx-auto text-zinc-600" />
                  <p className="text-sm font-medium text-zinc-200">
                    No approved suggestions yet
                  </p>
                  <p className="text-xs text-zinc-500 max-w-md mx-auto">
                    Approve one or more proposed changes in Code Suggestions before preparing an isolated contribution workspace.
                  </p>
                  <Button variant="secondary" size="sm" to="/suggestions">
                    Open Code Suggestions
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  {groupedApproved.map((group) => (
                    <div
                      key={group.session_id}
                      className="rounded-xl border border-white/[0.08] bg-[#09090b] p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="text-xs font-mono text-emerald-300">
                            {group.repository}#{group.issue_number}
                          </p>
                          <p className="text-sm font-medium text-zinc-100 mt-0.5">
                            {group.issue_title}
                          </p>
                        </div>
                        <span className="inline-flex items-center gap-1 text-[11px] font-mono text-zinc-400">
                          <GitCommitHorizontal className="h-3.5 w-3.5 text-emerald-400" />
                          {group.base_ref} @ {group.base_commit_sha.slice(0, 7)}
                        </span>
                      </div>

                      <div className="space-y-2">
                        {group.items.map((item) => {
                          const checked =
                            selectedSessionId === group.session_id &&
                            selectedSuggestionIds.includes(item.id)
                          return (
                            <label
                              key={item.id}
                              className={`flex items-start justify-between gap-3 rounded-lg border px-3 py-2.5 text-xs cursor-pointer transition-colors ${
                                checked
                                  ? 'border-emerald-500/35 bg-emerald-500/[0.08]'
                                  : 'border-white/[0.07] bg-zinc-900/40 hover:border-white/[0.15]'
                              }`}
                            >
                              <span className="flex items-start gap-2.5 min-w-0">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleSuggestion(group.session_id, item.id)}
                                  className="mt-0.5 h-4 w-4 rounded border-white/20 bg-zinc-900 accent-emerald-500"
                                />
                                <span className="min-w-0">
                                  <span className="block font-mono text-zinc-100 truncate">
                                    {item.file_path}
                                  </span>
                                  <span className="block text-[10px] font-mono text-zinc-500 mt-0.5">
                                    {item.change_type} · sha256:{' '}
                                    {(item.approved_content_sha256 || '').slice(0, 12)}…
                                  </span>
                                </span>
                              </span>
                              <span className="shrink-0 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-mono text-emerald-300">
                                Approved
                              </span>
                            </label>
                          )
                        })}
                      </div>
                    </div>
                  ))}

                  <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <p className="inline-flex items-center gap-2 text-xs text-zinc-400">
                      <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0" />
                      <span>
                        Remote commit &amp; blob SHA snapshot verification is always enforced before preparation.
                      </span>
                    </p>

                    <Button
                      variant="primary"
                      size="md"
                      onClick={handlePrepare}
                      disabled={preparing || selectedSuggestionIds.length === 0}
                    >
                      <ShieldCheck className="h-4 w-4" />
                      {preparing ? 'Preparing & Validating…' : 'Prepare Contribution'}
                    </Button>
                  </div>
                </div>
              )}

              {prepareError && (
                <div
                  role="alert"
                  className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3.5 text-xs text-red-200 flex items-start gap-2"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                  <span>{prepareError}</span>
                </div>
              )}
            </section>

            {/* Active Contribution Report */}
            {activeLoading && (
              <LoadingState label="Loading contribution report…" count={2} />
            )}

            {!activeLoading && activeError && (
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 text-sm text-red-200"
              >
                {activeError}
              </div>
            )}

            {!activeLoading && activePrep && (
              <section className="space-y-5">
                <div className="rounded-2xl border border-white/[0.1] bg-zinc-900/50 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-mono text-emerald-300">
                        {activePrep.repository}#{activePrep.issue_number} · Prep #{activePrep.id}
                      </p>
                      <h2 className="text-lg font-semibold text-zinc-50 mt-0.5">
                        {activePrep.issue_title}
                      </h2>
                    </div>
                    <span
                      className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-mono ${
                        (OVERALL_BADGES[activePrep.overall_status] || OVERALL_BADGES.failed)
                          .className
                      }`}
                    >
                      {(OVERALL_BADGES[activePrep.overall_status] || OVERALL_BADGES.failed).label}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                    {[
                      { label: 'Approval Verified', ok: activePrep.integrity.approval_verified },
                      { label: 'Snapshot Verified', ok: activePrep.integrity.snapshot_verified },
                      { label: 'Workspace Isolated', ok: activePrep.integrity.workspace_isolated },
                      { label: 'Target Repo Untouched', ok: activePrep.integrity.original_repo_preserved },
                    ].map((item) => (
                      <div
                        key={item.label}
                        className="rounded-xl border border-white/[0.08] bg-[#09090b] p-3 flex items-center gap-2"
                      >
                        {item.ok ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                        ) : (
                          <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0" />
                        )}
                        <span className="text-zinc-200 leading-tight">{item.label}</span>
                      </div>
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center gap-4 text-[11px] font-mono text-zinc-400 pt-2 border-t border-white/[0.07]">
                    <span>
                      Base: {activePrep.base_ref} @{' '}
                      <span className="text-emerald-300">
                        {activePrep.base_commit_sha.slice(0, 7)}
                      </span>
                    </span>
                    <span className="text-emerald-300">+{activePrep.total_lines_added}</span>
                    <span className="text-red-300">-{activePrep.total_lines_removed}</span>
                    <span>Workspace: {activePrep.workspace_status}</span>
                    <span>{new Date(activePrep.created_at).toLocaleString()}</span>
                  </div>

                  {activePrep.warnings.length > 0 && (
                    <div className="rounded-xl border border-amber-500/25 bg-amber-500/[0.07] p-3.5 space-y-1.5">
                      <p className="text-xs font-medium text-amber-200 flex items-center gap-1.5">
                        <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                        Warnings &amp; Notes
                      </p>
                      <ul className="list-disc list-inside text-xs text-amber-100/85 space-y-1">
                        {activePrep.warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>

                {/* Validation Checks */}
                <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <h3 className="text-sm font-semibold text-zinc-100">
                      Validation Report
                    </h3>
                    <div className="flex flex-wrap items-center gap-3">
                      <label className="inline-flex items-center gap-1.5 text-[11px] text-zinc-400 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={runProjectTests}
                          onChange={(e) => setRunProjectTests(e.target.checked)}
                          className="h-3.5 w-3.5 rounded border-white/20 bg-zinc-900 accent-emerald-500"
                        />
                        Include project test check
                      </label>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={handleRevalidate}
                        disabled={validating}
                      >
                        <Play className="h-3.5 w-3.5" />
                        {validating ? 'Validating…' : 'Re-run Validation'}
                      </Button>
                    </div>
                  </div>

                  {validateError && (
                    <div
                      role="alert"
                      className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200"
                    >
                      {validateError}
                    </div>
                  )}

                  <div className="divide-y divide-white/[0.06] rounded-xl border border-white/[0.07] bg-[#09090b]">
                    {activePrep.validation_checks.map((chk, idx) => {
                      const meta = CHECK_BADGES[chk.status] || CHECK_BADGES.not_run
                      const Icon = meta.icon
                      return (
                        <div
                          key={chk.id || `${chk.check_name}-${idx}`}
                          className="p-3.5 flex items-start justify-between gap-3 text-xs"
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${meta.className}`} />
                            <div className="min-w-0">
                              <p className="font-mono text-zinc-100">
                                {chk.check_name}
                                {chk.file_path && (
                                  <span className="text-zinc-500"> · {chk.file_path}</span>
                                )}
                              </p>
                              <p className="text-zinc-400 mt-0.5">{chk.message}</p>
                            </div>
                          </div>
                          <div className="shrink-0 text-right font-mono">
                            <span className={`block text-[11px] ${meta.className}`}>
                              {meta.label}
                            </span>
                            {chk.duration_ms !== null && chk.duration_ms !== undefined && (
                              <span className="block text-[10px] text-zinc-500">
                                {chk.duration_ms}ms
                              </span>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>

                {/* Final Diff Review */}
                <div className="space-y-4">
                  <h3 className="text-sm font-semibold text-zinc-100">
                    Prepared Files &amp; Final Diff Review
                  </h3>
                  {activePrep.files.map((file) => (
                    <div
                      key={file.id}
                      className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <FileCode2 className="h-4 w-4 text-emerald-400 shrink-0" />
                          <span className="text-sm font-mono text-zinc-100 truncate">
                            {file.file_path}
                          </span>
                          <span className="rounded-full border border-white/[0.12] bg-zinc-900 px-2 py-0.5 text-[10px] font-mono text-zinc-300">
                            {file.change_type}
                          </span>
                        </div>
                        <div className="text-xs font-mono flex items-center gap-2">
                          <span className="text-emerald-300">+{file.lines_added}</span>
                          <span className="text-red-300">-{file.lines_removed}</span>
                          <span className="text-zinc-500">{file.size_bytes} B</span>
                        </div>
                      </div>
                      <UnifiedDiffViewer
                        filePath={file.file_path}
                        originalContent={file.original_content}
                        proposedContent={file.proposed_content}
                        unifiedDiff={file.unified_diff}
                        changeType={file.change_type}
                      />
                    </div>
                  ))}
                </div>
              </section>
            )}
          </div>

          {/* Sidebar: Past Preparations */}
          <aside className="lg:col-span-4 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-zinc-100">
                Preparation History
              </h2>
              <span className="text-xs font-mono text-zinc-500">
                {preparations.length}
              </span>
            </div>

            {prepsError && (
              <div
                role="alert"
                className="rounded-xl border border-amber-500/25 bg-amber-500/[0.07] p-3 text-xs text-amber-200 flex items-start gap-2"
              >
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-400" />
                <span>{prepsError}</span>
              </div>
            )}

            {deleteError && (
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200 flex items-start gap-2"
              >
                <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-red-400" />
                <span>{deleteError}</span>
              </div>
            )}

            {prepsLoading ? (
              <div className="rounded-xl border border-white/[0.07] bg-[#0f0f12] p-4 text-xs text-zinc-400">
                Loading preparations…
              </div>
            ) : preparations.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/[0.1] bg-[#0f0f12]/70 p-5 text-center text-xs text-zinc-500">
                No contribution preparations yet.
              </div>
            ) : (
              <div className="space-y-2.5">
                {preparations.map((p) => {
                  const isActive = activePrep?.id === p.id
                  const badge = OVERALL_BADGES[p.overall_status] || OVERALL_BADGES.failed
                  return (
                    <div
                      key={p.id}
                      className={`rounded-xl border p-3.5 transition-colors ${
                        isActive
                          ? 'border-emerald-500/35 bg-emerald-500/[0.07]'
                          : 'border-white/[0.08] bg-[#0f0f12] hover:border-white/[0.15]'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setSearchParams({ prep: String(p.id) })}
                          className="text-left min-w-0 flex-1 cursor-pointer"
                        >
                          <p className="text-xs font-mono text-emerald-300 truncate">
                            {p.repository}#{p.issue_number}
                          </p>
                          <p className="mt-1 text-xs font-medium text-zinc-100 line-clamp-2">
                            {p.issue_title}
                          </p>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setDeleteError('')
                            setConfirmDeleteId(p.id)
                          }}
                          disabled={deletingId === p.id}
                          aria-label={`Delete preparation ${p.id}`}
                          className="p-1 text-zinc-500 hover:text-red-300 transition-colors cursor-pointer disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      {confirmDeleteId === p.id && (
                        <div className="mt-3 rounded-lg border border-red-500/25 bg-red-500/[0.08] p-2.5 space-y-2">
                          <p className="text-[11px] text-red-100 leading-snug">
                            Delete Prep #{p.id} ({p.repository}#{p.issue_number})? Its isolated prepared workspace will be removed.
                          </p>
                          <div className="flex items-center justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={deletingId === p.id}
                              className="rounded-md border border-white/[0.1] bg-zinc-900 px-2.5 py-1 text-[11px] text-zinc-300 hover:bg-zinc-800 cursor-pointer disabled:opacity-50"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeletePrep(p.id)}
                              disabled={deletingId === p.id}
                              className="rounded-md border border-red-500/40 bg-red-500/20 px-2.5 py-1 text-[11px] font-medium text-red-200 hover:bg-red-500/30 cursor-pointer disabled:opacity-50"
                            >
                              {deletingId === p.id ? 'Deleting…' : 'Confirm Delete'}
                            </button>
                          </div>
                        </div>
                      )}

                      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono">
                        <span className={`rounded-full border px-2 py-0.5 ${badge.className}`}>
                          {badge.label}
                        </span>
                        <span className="text-zinc-500">
                          {p.file_count} file{p.file_count === 1 ? '' : 's'} · +{p.lines_added}/-{p.lines_removed}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </aside>
        </div>
      )}
    </AppLayout>
  )
}
