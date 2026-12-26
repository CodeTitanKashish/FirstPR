import { useState, useEffect, useCallback } from 'react'
import { useSearchParams, useLocation } from 'react-router-dom'
import {
  GitPullRequest,
  GitBranch,
  ShieldAlert,
  ShieldCheck,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  AlertCircle,
  Copy,
  Check,
  Trash2,
  LogIn,
  FileCode2,
  Save,
  ThumbsUp,
  ThumbsDown,
} from 'lucide-react'
import AppLayout from '../components/AppLayout'
import Button from '../components/Button'
import EmptyState from '../components/EmptyState'
import LoadingState from '../components/LoadingState'
import UnifiedDiffViewer from '../components/UnifiedDiffViewer'
import { useAuth } from '../context/AuthContext'
import {
  createPRPreparation,
  decidePRPreparation,
  deletePRPreparation,
  fetchEligiblePRPreparations,
  fetchPRPreparationDetail,
  fetchPRPreparations,
  updatePRPreparation,
} from '../services/api'

const STATUS_BADGES = {
  draft: {
    label: 'Draft',
    className: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  },
  approved: {
    label: 'Approved',
    className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  },
  rejected: {
    label: 'Rejected',
    className: 'border-red-500/30 bg-red-500/10 text-red-300',
  },
  stale: {
    label: 'Stale',
    className: 'border-red-500/30 bg-red-500/10 text-red-300',
  },
}

function CopyButton({ value, label }) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value || '')
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1 rounded-md border border-white/[0.1] bg-zinc-900 px-2 py-1 text-[11px] font-mono text-zinc-300 hover:border-emerald-500/35 hover:text-emerald-300 transition-colors cursor-pointer"
      aria-label={`Copy ${label}`}
    >
      {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
      {copied ? 'Copied' : `Copy ${label}`}
    </button>
  )
}

export default function PullRequestsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const { isAuthenticated, loading: authLoading } = useAuth()

  const urlPrId = searchParams.get('pr') || ''

  const [eligible, setEligible] = useState([])
  const [eligibleLoading, setEligibleLoading] = useState(false)
  const [eligibleError, setEligibleError] = useState('')
  const [selectedPrepId, setSelectedPrepId] = useState(null)

  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')

  const [packages, setPackages] = useState([])
  const [packagesLoading, setPackagesLoading] = useState(false)
  const [packagesError, setPackagesError] = useState('')

  const [activePr, setActivePr] = useState(null)
  const [activeLoading, setActiveLoading] = useState(false)
  const [activeError, setActiveError] = useState('')

  const [branchDraft, setBranchDraft] = useState('')
  const [titleDraft, setTitleDraft] = useState('')
  const [bodyDraft, setBodyDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saveSuccess, setSaveSuccess] = useState('')

  const [decisionNote, setDecisionNote] = useState('')
  const [deciding, setDeciding] = useState(false)
  const [decisionError, setDecisionError] = useState('')

  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [deletingId, setDeletingId] = useState(null)
  const [deleteError, setDeleteError] = useState('')

  const loadLists = useCallback(
    async (signal) => {
      if (!isAuthenticated) {
        setEligible([])
        setPackages([])
        return
      }
      setEligibleLoading(true)
      setPackagesLoading(true)
      setEligibleError('')
      setPackagesError('')

      const [eligRes, pkgRes] = await Promise.allSettled([
        fetchEligiblePRPreparations({ signal }),
        fetchPRPreparations({ signal }),
      ])
      if (signal?.aborted) return

      if (eligRes.status === 'fulfilled') {
        setEligible(eligRes.value)
      } else if (eligRes.reason?.name !== 'AbortError') {
        setEligibleError(eligRes.reason?.message || 'Could not load eligible contributions.')
      }

      if (pkgRes.status === 'fulfilled') {
        setPackages(pkgRes.value)
      } else if (pkgRes.reason?.name !== 'AbortError') {
        setPackagesError(pkgRes.reason?.message || 'Could not load pull request packages.')
      }

      setEligibleLoading(false)
      setPackagesLoading(false)
    },
    [isAuthenticated]
  )

  useEffect(() => {
    if (authLoading) return
    const controller = new AbortController()
    loadLists(controller.signal)
    return () => controller.abort()
  }, [authLoading, loadLists])

  useEffect(() => {
    if (!isAuthenticated || authLoading) return
    if (!urlPrId) {
      setActivePr(null)
      setActiveError('')
      return
    }
    const controller = new AbortController()
    setActiveLoading(true)
    setActiveError('')
    setSaveSuccess('')
    setSaveError('')
    setDecisionError('')
    fetchPRPreparationDetail(urlPrId, { signal: controller.signal })
      .then((data) => {
        setActivePr(data)
        setBranchDraft(data.proposed_branch_name)
        setTitleDraft(data.pr_title)
        setBodyDraft(data.pr_body)
        setDecisionNote('')
      })
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setActivePr(null)
          setActiveError(err.message || 'Unable to load pull request package.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setActiveLoading(false)
      })
    return () => controller.abort()
  }, [urlPrId, isAuthenticated, authLoading])

  const handleCreate = async () => {
    if (!selectedPrepId || creating) return
    setCreating(true)
    setCreateError('')
    try {
      const created = await createPRPreparation({ preparation_id: selectedPrepId })
      setActivePr(created)
      setBranchDraft(created.proposed_branch_name)
      setTitleDraft(created.pr_title)
      setBodyDraft(created.pr_body)
      setSearchParams({ pr: String(created.id) })
      loadLists()
    } catch (err) {
      setCreateError(err?.message || 'Could not prepare pull request package.')
    } finally {
      setCreating(false)
    }
  }

  const handleSaveDraft = async (event) => {
    event.preventDefault()
    if (!activePr || activePr.status !== 'draft' || saving) return
    setSaving(true)
    setSaveError('')
    setSaveSuccess('')
    try {
      const updated = await updatePRPreparation(activePr.id, {
        proposed_branch_name: branchDraft,
        pr_title: titleDraft,
        pr_body: bodyDraft,
      })
      setActivePr(updated)
      setBranchDraft(updated.proposed_branch_name)
      setTitleDraft(updated.pr_title)
      setBodyDraft(updated.pr_body)
      setSaveSuccess('Draft saved and package integrity hash recomputed.')
      loadLists()
    } catch (err) {
      setSaveError(err?.message || 'Could not update draft package.')
    } finally {
      setSaving(false)
    }
  }

  const handleDecision = async (decision) => {
    if (!activePr || activePr.status !== 'draft' || deciding) return
    setDeciding(true)
    setDecisionError('')
    setSaveSuccess('')
    try {
      const updated = await decidePRPreparation(activePr.id, {
        decision,
        confirm_package_sha256: activePr.package_sha256,
        approval_note: decisionNote,
      })
      setActivePr(updated)
      setDecisionNote('')
      loadLists()
    } catch (err) {
      setDecisionError(err?.message || 'Could not record decision. Reload the package and retry.')
    } finally {
      setDeciding(false)
    }
  }

  const handleDelete = async (prId) => {
    setDeletingId(prId)
    setDeleteError('')
    try {
      await deletePRPreparation(prId)
      setConfirmDeleteId(null)
      setPackages((prev) => prev.filter((p) => p.id !== prId))
      if (activePr?.id === prId) {
        setActivePr(null)
        setSearchParams({})
      }
    } catch (err) {
      setDeleteError(err?.message || 'Could not delete pull request package.')
    } finally {
      setDeletingId(null)
    }
  }

  const returnTo = `${location.pathname}${location.search}`
  const isDraft = activePr?.status === 'draft'

  return (
    <AppLayout
      eyebrow="Pull Requests"
      title="Pull Requests"
      subtitle="Prepare, verify, edit, and review a complete pull request package from a validated contribution before deciding how to submit it."
    >
      <div className="mb-6 rounded-xl border border-amber-500/25 bg-amber-500/[0.06] px-4 py-3 flex items-start gap-2.5 text-xs sm:text-sm text-amber-100">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
        <p>
          <strong>PR preparation package only.</strong> No commits, pushes, or GitHub pull requests have been created.
        </p>
      </div>

      {authLoading ? (
        <LoadingState label="Checking session…" count={2} />
      ) : !isAuthenticated ? (
        <EmptyState
          icon={LogIn}
          title="Sign in to prepare pull request packages"
          description="Sign in to select verified contributions, draft pull request metadata, and review integrity-checked packages."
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
            {/* Step 1: Eligible contributions */}
            <section className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-zinc-100">
                  1. Select Verified Contribution
                </h2>
                <span className="text-[11px] font-mono text-zinc-500">
                  Verified snapshots only
                </span>
              </div>

              {eligibleError && (
                <div
                  role="alert"
                  className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200 flex items-start gap-2"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-red-400" />
                  <span>{eligibleError}</span>
                </div>
              )}

              {eligibleLoading ? (
                <LoadingState label="Loading eligible contributions…" count={1} />
              ) : eligible.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/[0.1] bg-[#09090b] p-5 text-center space-y-2">
                  <GitPullRequest className="h-5 w-5 mx-auto text-zinc-600" />
                  <p className="text-sm font-medium text-zinc-200">
                    No eligible contributions yet
                  </p>
                  <p className="text-xs text-zinc-500 max-w-md mx-auto">
                    Prepare and validate an approved suggestion in Contributions before creating a pull request package.
                  </p>
                  <Button variant="secondary" size="sm" to="/contributions">
                    Open Contributions
                  </Button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {eligible.map((item) => {
                    const selected = selectedPrepId === item.id
                    return (
                      <label
                        key={item.id}
                        className={`flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-xs cursor-pointer transition-colors ${
                          selected
                            ? 'border-emerald-500/35 bg-emerald-500/[0.08]'
                            : 'border-white/[0.08] bg-[#09090b] hover:border-white/[0.15]'
                        }`}
                      >
                        <span className="flex items-start gap-2.5 min-w-0">
                          <input
                            type="radio"
                            name="eligible_prep"
                            checked={selected}
                            onChange={() => setSelectedPrepId(item.id)}
                            className="mt-0.5 h-4 w-4 accent-emerald-500"
                          />
                          <span className="min-w-0">
                            <span className="block font-mono text-emerald-300">
                              {item.repository}#{item.issue_number} · Prep #{item.id}
                            </span>
                            <span className="block text-sm font-medium text-zinc-100 mt-0.5">
                              {item.issue_title}
                            </span>
                            <span className="block text-[11px] font-mono text-zinc-500 mt-0.5">
                              {item.base_ref} @ {item.base_commit_sha.slice(0, 7)} · {item.file_count} file{item.file_count === 1 ? '' : 's'} · +{item.lines_added}/-{item.lines_removed}
                            </span>
                          </span>
                        </span>
                        <span className="shrink-0 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-mono text-emerald-300">
                          {item.overall_status}
                        </span>
                      </label>
                    )
                  })}

                  <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <p className="inline-flex items-center gap-2 text-xs text-zinc-400">
                      <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0" />
                      <span>
                        Commit SHA, blob SHA, and workspace SHA-256 checks are re-verified remotely.
                      </span>
                    </p>
                    <Button
                      variant="primary"
                      size="md"
                      onClick={handleCreate}
                      disabled={creating || !selectedPrepId}
                    >
                      <GitPullRequest className="h-4 w-4" />
                      {creating ? 'Creating Package…' : 'Prepare PR Package'}
                    </Button>
                  </div>
                </div>
              )}

              {createError && (
                <div
                  role="alert"
                  className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3.5 text-xs text-red-200 flex items-start gap-2"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                  <span>{createError}</span>
                </div>
              )}
            </section>

            {/* Active PR Package */}
            {activeLoading && <LoadingState label="Loading pull request package…" count={2} />}

            {!activeLoading && activeError && (
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 text-sm text-red-200"
              >
                {activeError}
              </div>
            )}

            {!activeLoading && activePr && (
              <section className="space-y-5">
                <div className="rounded-2xl border border-white/[0.1] bg-zinc-900/50 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-mono text-emerald-300">
                        {activePr.repository}#{activePr.issue_number} · Package #{activePr.id}
                      </p>
                      <h2 className="text-lg font-semibold text-zinc-50 mt-0.5">
                        {activePr.pr_title}
                      </h2>
                    </div>
                    <span
                      className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-mono ${
                        (STATUS_BADGES[activePr.status] || STATUS_BADGES.stale).className
                      }`}
                    >
                      {(STATUS_BADGES[activePr.status] || STATUS_BADGES.stale).label}
                    </span>
                  </div>

                  {/* Integrity checklist */}
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
                    {[
                      { label: 'Parent Status Eligible', ok: activePr.integrity.parent_status_eligible },
                      { label: 'Approval Verified', ok: activePr.integrity.approval_verified },
                      { label: 'Remote Snapshot Verified', ok: activePr.integrity.snapshot_verified },
                      { label: 'Workspace Isolated', ok: activePr.integrity.workspace_isolated },
                      { label: 'Workspace Files Verified', ok: activePr.integrity.workspace_files_verified },
                      { label: 'Package Hash Valid', ok: activePr.integrity.package_hash_valid },
                    ].map((item) => (
                      <div
                        key={item.label}
                        className="rounded-xl border border-white/[0.08] bg-[#09090b] p-2.5 flex items-center gap-2"
                      >
                        {item.ok ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                        ) : (
                          <XCircle className="h-4 w-4 text-red-400 shrink-0" />
                        )}
                        <span className="text-zinc-200 leading-tight">{item.label}</span>
                      </div>
                    ))}
                  </div>

                  <p className="text-[11px] font-mono text-zinc-500 break-all">
                    Package SHA-256: <span className="text-zinc-300">{activePr.package_sha256}</span>
                  </p>

                  {!activePr.integrity.package_hash_valid && (
                    <div
                      role="alert"
                      className="rounded-xl border border-red-500/30 bg-red-500/[0.08] p-3 text-xs text-red-200 flex items-start gap-2"
                    >
                      <AlertTriangle className="h-4 w-4 text-red-400 shrink-0 mt-0.5" />
                      <span>
                        Package integrity hash mismatch detected. Approval is blocked until the package is verified.
                      </span>
                    </div>
                  )}
                </div>

                {/* Branch / Title / Description editor (editable only while draft) */}
                <form
                  onSubmit={handleSaveDraft}
                  className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-zinc-100 inline-flex items-center gap-2">
                      <GitBranch className="h-4 w-4 text-emerald-400" />
                      Pull Request Details
                    </h3>
                    <span className="text-[11px] font-mono text-zinc-500">
                      {isDraft ? 'Editable draft' : 'Locked after decision'}
                    </span>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="pr-branch" className="text-xs font-medium text-zinc-300">
                        Proposed Branch Name
                      </label>
                      <CopyButton value={branchDraft} label="Branch" />
                    </div>
                    <input
                      id="pr-branch"
                      type="text"
                      value={branchDraft}
                      onChange={(e) => setBranchDraft(e.target.value)}
                      disabled={!isDraft || saving}
                      className="h-9 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-xs font-mono text-zinc-100 disabled:opacity-70 focus:border-emerald-500/40 focus:outline-none"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="pr-title" className="text-xs font-medium text-zinc-300">
                        PR Title
                      </label>
                      <CopyButton value={titleDraft} label="Title" />
                    </div>
                    <input
                      id="pr-title"
                      type="text"
                      value={titleDraft}
                      onChange={(e) => setTitleDraft(e.target.value)}
                      disabled={!isDraft || saving}
                      className="h-9 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-sm text-zinc-100 disabled:opacity-70 focus:border-emerald-500/40 focus:outline-none"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <label htmlFor="pr-body" className="text-xs font-medium text-zinc-300">
                        PR Description (Markdown)
                      </label>
                      <CopyButton value={bodyDraft} label="Description" />
                    </div>
                    <textarea
                      id="pr-body"
                      rows={10}
                      value={bodyDraft}
                      onChange={(e) => setBodyDraft(e.target.value)}
                      disabled={!isDraft || saving}
                      className="w-full rounded-lg border border-white/[0.1] bg-[#09090b] p-3 text-xs font-mono text-zinc-100 leading-relaxed disabled:opacity-70 focus:border-emerald-500/40 focus:outline-none"
                    />
                  </div>

                  {saveError && (
                    <div role="alert" className="rounded-lg border border-red-500/25 bg-red-500/[0.08] p-2.5 text-xs text-red-200">
                      {saveError}
                    </div>
                  )}
                  {saveSuccess && (
                    <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/[0.08] p-2.5 text-xs text-emerald-200">
                      {saveSuccess}
                    </div>
                  )}

                  {isDraft && (
                    <div className="flex justify-end">
                      <Button type="submit" variant="secondary" size="sm" disabled={saving}>
                        <Save className="h-3.5 w-3.5" />
                        {saving ? 'Saving…' : 'Save Draft Changes'}
                      </Button>
                    </div>
                  )}
                </form>

                {/* Explicit approval / rejection */}
                <div className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-3">
                  <h3 className="text-sm font-semibold text-zinc-100">
                    Package Review Decision
                  </h3>
                  {isDraft ? (
                    <>
                      <p className="text-xs text-zinc-400">
                        Approving records your review of this PR preparation package only. It does not commit, push, or open a pull request on GitHub.
                      </p>
                      <input
                        type="text"
                        value={decisionNote}
                        onChange={(e) => setDecisionNote(e.target.value)}
                        maxLength={500}
                        placeholder="Optional review note (up to 500 chars)"
                        className="h-9 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
                      />
                      {decisionError && (
                        <div role="alert" className="rounded-lg border border-red-500/25 bg-red-500/[0.08] p-2.5 text-xs text-red-200">
                          {decisionError}
                        </div>
                      )}
                      <div className="flex flex-wrap gap-2.5 pt-1">
                        <Button
                          variant="primary"
                          size="sm"
                          onClick={() => handleDecision('approved')}
                          disabled={deciding || !activePr.integrity.package_hash_valid}
                        >
                          <ThumbsUp className="h-3.5 w-3.5" />
                          {deciding ? 'Recording…' : 'Approve Package'}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => handleDecision('rejected')}
                          disabled={deciding}
                        >
                          <ThumbsDown className="h-3.5 w-3.5" />
                          Reject Package
                        </Button>
                      </div>
                    </>
                  ) : (
                    <div className="text-xs text-zinc-300 space-y-1">
                      <p>
                        Status: <strong className="uppercase">{activePr.status}</strong>
                        {activePr.approved_at && (
                          <span className="text-zinc-500"> · {new Date(activePr.approved_at).toLocaleString()}</span>
                        )}
                      </p>
                      {activePr.approval_note && (
                        <p className="text-zinc-400">Note: {activePr.approval_note}</p>
                      )}
                    </div>
                  )}
                </div>

                {/* Diff review */}
                <div className="space-y-4">
                  <h3 className="text-sm font-semibold text-zinc-100">
                    Final Diff Review
                  </h3>
                  {activePr.files.map((file) => (
                    <div
                      key={file.file_path}
                      className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <FileCode2 className="h-4 w-4 text-emerald-400 shrink-0" />
                          <span className="text-sm font-mono text-zinc-100 truncate">
                            {file.file_path}
                          </span>
                        </div>
                        <div className="text-xs font-mono flex items-center gap-2">
                          <span className="text-emerald-300">+{file.lines_added}</span>
                          <span className="text-red-300">-{file.lines_removed}</span>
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

          {/* Package history sidebar */}
          <aside className="lg:col-span-4 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-zinc-100">Package History</h2>
              <span className="text-xs font-mono text-zinc-500">{packages.length}</span>
            </div>

            {packagesError && (
              <div role="alert" className="rounded-xl border border-amber-500/25 bg-amber-500/[0.07] p-3 text-xs text-amber-200">
                {packagesError}
              </div>
            )}

            {deleteError && (
              <div role="alert" className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-3 text-xs text-red-200">
                {deleteError}
              </div>
            )}

            {packagesLoading ? (
              <div className="rounded-xl border border-white/[0.07] bg-[#0f0f12] p-4 text-xs text-zinc-400">
                Loading packages…
              </div>
            ) : packages.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/[0.1] bg-[#0f0f12]/70 p-5 text-center text-xs text-zinc-500">
                No pull request packages yet.
              </div>
            ) : (
              <div className="space-y-2.5">
                {packages.map((p) => {
                  const isActive = activePr?.id === p.id
                  const badge = STATUS_BADGES[p.status] || STATUS_BADGES.stale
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
                          onClick={() => setSearchParams({ pr: String(p.id) })}
                          className="text-left min-w-0 flex-1 cursor-pointer"
                        >
                          <p className="text-xs font-mono text-emerald-300 truncate">
                            {p.repository}#{p.issue_number}
                          </p>
                          <p className="mt-1 text-xs font-medium text-zinc-100 line-clamp-2">
                            {p.pr_title}
                          </p>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setDeleteError('')
                            setConfirmDeleteId(p.id)
                          }}
                          disabled={deletingId === p.id}
                          aria-label={`Delete package ${p.id}`}
                          className="p-1 text-zinc-500 hover:text-red-300 transition-colors cursor-pointer disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      {confirmDeleteId === p.id && (
                        <div className="mt-3 rounded-lg border border-red-500/25 bg-red-500/[0.08] p-2.5 space-y-2">
                          <p className="text-[11px] text-red-100 leading-snug">
                            Delete PR Package #{p.id} ({p.repository}#{p.issue_number})?
                          </p>
                          <div className="flex items-center justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              disabled={deletingId === p.id}
                              className="rounded-md border border-white/[0.1] bg-zinc-900 px-2.5 py-1 text-[11px] text-zinc-300 hover:bg-zinc-800 cursor-pointer"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDelete(p.id)}
                              disabled={deletingId === p.id}
                              className="rounded-md border border-red-500/40 bg-red-500/20 px-2.5 py-1 text-[11px] font-medium text-red-200 hover:bg-red-500/30 cursor-pointer"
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
