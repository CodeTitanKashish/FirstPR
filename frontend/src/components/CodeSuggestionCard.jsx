import { useState } from 'react'
import {
  FileCode2,
  CheckCircle2,
  XCircle,
  Clock,
  AlertTriangle,
  FlaskConical,
  ShieldAlert,
} from 'lucide-react'
import Button from './Button'
import UnifiedDiffViewer from './UnifiedDiffViewer'

const STATUS_STYLES = {
  pending: {
    label: 'Pending',
    icon: Clock,
    className: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
  },
  approved: {
    label: 'Approved',
    icon: CheckCircle2,
    className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
  },
  rejected: {
    label: 'Rejected',
    icon: XCircle,
    className: 'border-red-500/30 bg-red-500/10 text-red-300',
  },
}

export default function CodeSuggestionCard({
  suggestion,
  onSubmitDecision,
  deciding = false,
}) {
  const [confirmingDecision, setConfirmingDecision] = useState(null) // 'approved' | 'rejected' | null
  const [decisionNote, setDecisionNote] = useState('')
  const [localError, setLocalError] = useState('')

  const statusMeta = STATUS_STYLES[suggestion.status] || STATUS_STYLES.pending
  const StatusIcon = statusMeta.icon
  const isPending = suggestion.status === 'pending'

  const handleConfirm = async () => {
    if (!confirmingDecision || !onSubmitDecision) return
    setLocalError('')
    try {
      await onSubmitDecision(suggestion.id, {
        decision: confirmingDecision,
        decision_note: decisionNote.trim() || null,
        confirm_base_commit_sha: suggestion.base_commit_sha,
        confirm_original_blob_sha:
          suggestion.change_type === 'modify'
            ? suggestion.original_blob_sha || null
            : null,
      })
      setConfirmingDecision(null)
      setDecisionNote('')
    } catch (err) {
      if (err?.status === 409) {
        setLocalError(
          `${err.message || 'This suggestion snapshot is out of date.'} Please reload the session before submitting a decision.`
        )
      } else {
        setLocalError(err.message || 'Could not record your decision.')
      }
    }
  }

  return (
    <article className="rounded-2xl border border-white/[0.09] bg-[#0f0f12] p-5 sm:p-6 space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 font-mono text-sm font-semibold text-zinc-100 break-all">
              <FileCode2 className="h-4 w-4 shrink-0 text-emerald-400" />
              {suggestion.file_path}
            </span>
            <span className="rounded-md border border-white/[0.1] bg-zinc-900 px-2 py-0.5 text-[11px] font-mono uppercase text-zinc-300">
              {suggestion.change_type}
            </span>
          </div>

          <div className="mt-1.5 flex flex-wrap items-center gap-3 text-[11px] font-mono text-zinc-500">
            <span>base {suggestion.base_commit_sha?.slice(0, 7)}</span>
            {suggestion.original_blob_sha && (
              <span>blob {suggestion.original_blob_sha.slice(0, 7)}</span>
            )}
          </div>
        </div>

        <span
          className={`inline-flex shrink-0 items-center gap-1.5 self-start rounded-full border px-3 py-1 text-xs font-medium ${statusMeta.className}`}
        >
          <StatusIcon className="h-3.5 w-3.5" />
          {statusMeta.label}
        </span>
      </div>

      {/* Summary & Rationale */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            AI Summary
          </p>
          <p className="mt-1.5 text-sm text-zinc-200 leading-relaxed">
            {suggestion.explanation}
          </p>
        </div>

        <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Reasoning
          </p>
          <p className="mt-1.5 text-sm text-zinc-300 leading-relaxed">
            {suggestion.rationale}
          </p>
        </div>
      </div>

      {/* Diff viewer */}
      <UnifiedDiffViewer
        unifiedDiff={suggestion.unified_diff}
        originalContent={suggestion.original_content}
        proposedContent={suggestion.proposed_content}
        changeType={suggestion.change_type}
      />

      {/* Risks & Verification Steps */}
      {(suggestion.risks?.length > 0 || suggestion.test_guidance?.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
            <p className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-300">
              <AlertTriangle className="h-3.5 w-3.5" />
              Risks &amp; Caveats
            </p>
            {suggestion.risks?.length > 0 ? (
              <ul className="mt-2 space-y-1.5 text-xs text-zinc-300 list-disc pl-4">
                {suggestion.risks.map((risk, idx) => (
                  <li key={idx}>{risk}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-zinc-500">No specific risks noted.</p>
            )}
          </div>

          <div className="rounded-xl border border-white/[0.06] bg-zinc-900/40 p-4">
            <p className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <FlaskConical className="h-3.5 w-3.5" />
              Verification Steps
            </p>
            {suggestion.test_guidance?.length > 0 ? (
              <ul className="mt-2 space-y-1.5 text-xs text-zinc-300 list-disc pl-4">
                {suggestion.test_guidance.map((step, idx) => (
                  <li key={idx}>{step}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-zinc-500">Run the project test suite locally.</p>
            )}
          </div>
        </div>
      )}

      {/* Human Approval / Rejection Controls */}
      <div className="pt-4 border-t border-white/[0.07]">
        {isPending ? (
          confirmingDecision ? (
            <div className="rounded-xl border border-white/[0.1] bg-zinc-900/60 p-4 space-y-3">
              <div className="flex items-start gap-2.5 text-xs text-zinc-300">
                <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
                <div>
                  <p className="font-semibold text-zinc-100">
                    Confirm {confirmingDecision === 'approved' ? 'Approval' : 'Rejection'}
                  </p>
                  <p className="mt-0.5 text-zinc-400">
                    {confirmingDecision === 'approved'
                      ? 'This records your conceptual approval and SHA-256 snapshot hash in your workspace. No files, commits, or pull requests will be created.'
                      : 'This marks the proposed change as rejected in your session history.'}
                  </p>
                </div>
              </div>

              <div>
                <label
                  htmlFor={`note-${suggestion.id}`}
                  className="block text-[11px] font-medium text-zinc-400 mb-1"
                >
                  Optional decision note (max 500 characters)
                </label>
                <textarea
                  id={`note-${suggestion.id}`}
                  value={decisionNote}
                  onChange={(e) => setDecisionNote(e.target.value)}
                  maxLength={500}
                  rows={2}
                  placeholder="Why are you approving or rejecting this change?"
                  className="w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
                />
              </div>

              {localError && (
                <p role="alert" className="text-xs text-red-300">
                  {localError}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant={confirmingDecision === 'approved' ? 'primary' : 'outline'}
                  size="sm"
                  onClick={handleConfirm}
                  disabled={deciding}
                  className={
                    confirmingDecision === 'rejected'
                      ? 'border-red-500/35 bg-red-500/15 text-red-200 hover:bg-red-500/25'
                      : ''
                  }
                >
                  {deciding
                    ? 'Saving…'
                    : confirmingDecision === 'approved'
                    ? 'Confirm Approve'
                    : 'Confirm Reject'}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setConfirmingDecision(null)
                    setLocalError('')
                  }}
                  disabled={deciding}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-zinc-400">
                Review the diff above and decide whether to approve or reject this proposal.
              </p>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setConfirmingDecision('rejected')}
                  className="hover:border-red-500/30 hover:bg-red-500/10 hover:text-red-300"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Reject
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setConfirmingDecision('approved')}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Approve
                </Button>
              </div>
            </div>
          )
        ) : (
          <div className="rounded-xl border border-white/[0.07] bg-zinc-900/40 p-3.5 text-xs text-zinc-400 space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-zinc-200">
                Decision recorded: <span className="capitalize">{suggestion.status}</span>
              </span>
              {suggestion.decided_at && (
                <span>{new Date(suggestion.decided_at).toLocaleString()}</span>
              )}
            </div>
            {suggestion.decision_note && (
              <p className="text-zinc-300">Note: {suggestion.decision_note}</p>
            )}
            {suggestion.approved_content_sha256 && (
              <p className="font-mono text-[11px] text-zinc-500 break-all">
                Integrity SHA-256: {suggestion.approved_content_sha256}
              </p>
            )}
          </div>
        )}
      </div>
    </article>
  )
}
