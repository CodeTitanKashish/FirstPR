import {
  CircleDot,
  MessageSquare,
  ExternalLink,
  Clock,
  Bookmark,
  BookmarkCheck,
  Sparkles,
  FileCode2,
} from 'lucide-react'

function formatDate(isoString) {
  if (!isoString) return ''
  try {
    return new Date(isoString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    })
  } catch {
    return isoString
  }
}

export default function IssueCard({
  issue,
  repository,
  bookmarkEntry = null,
  onToggleBookmark,
  bookmarking = false,
  onAskMentor,
  onSuggestCode,
}) {
  const descriptionPreview = issue.body
    ? issue.body.replace(/[#>*_`]/g, '').replace(/\s+/g, ' ').trim().slice(0, 180)
    : 'No description provided for this issue.'
  const isBookmarked = Boolean(bookmarkEntry)

  return (
    <article className="group rounded-xl border border-white/[0.08] bg-[#0f0f12] p-5 transition-all duration-150 hover:border-white/[0.16] hover:bg-[#121216]">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono text-zinc-500">
            <span className="inline-flex items-center gap-1 text-emerald-400">
              <CircleDot className="h-3.5 w-3.5" />
              #{issue.number}
            </span>
            {repository && (
              <>
                <span className="text-zinc-700">·</span>
                <span className="text-zinc-400 truncate">{repository}</span>
              </>
            )}
          </div>

          <h3 className="mt-1.5 text-base font-semibold leading-snug text-zinc-100 group-hover:text-white">
            {issue.title}
          </h3>

          <p className="mt-2 text-sm leading-relaxed text-zinc-400">
            {descriptionPreview}
            {issue.body && issue.body.length > 180 ? '…' : ''}
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {onAskMentor && (
            <button
              type="button"
              onClick={() => onAskMentor(issue, repository)}
              className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 hover:text-emerald-200 transition-colors cursor-pointer"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Ask Mentor
            </button>
          )}
          {onSuggestCode && (
            <button
              type="button"
              onClick={() => onSuggestCode(issue, repository)}
              className="inline-flex items-center gap-1.5 rounded-md border border-white/10 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 hover:text-white transition-colors cursor-pointer"
            >
              <FileCode2 className="h-3.5 w-3.5 text-emerald-400" />
              Suggest Code
            </button>
          )}
          {onToggleBookmark && (
            <button
              type="button"
              onClick={() => onToggleBookmark(issue, bookmarkEntry, descriptionPreview)}
              disabled={bookmarking}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 cursor-pointer ${isBookmarked
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15'
                : 'border-white/10 bg-zinc-900 text-zinc-200 hover:bg-zinc-800 hover:text-white'
                }`}
            >
              {isBookmarked ? (
                <BookmarkCheck className="h-3.5 w-3.5 text-emerald-400" />
              ) : (
                <Bookmark className="h-3.5 w-3.5" />
              )}
              {bookmarking ? 'Updating…' : isBookmarked ? 'Bookmarked' : 'Bookmark'}
            </button>
          )}
          {issue.html_url && (
            <a
              href={issue.html_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-white/10 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 hover:text-white transition-colors"
            >
              View on GitHub
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>

      {/* Labels + meta footer */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-white/[0.06]">
        <div className="flex flex-wrap items-center gap-1.5">
          {issue.labels && issue.labels.length > 0 ? (
            issue.labels.map((label) => {
              const isBeginner = label.toLowerCase() === 'good first issue'
              return (
                <span
                  key={label}
                  className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium border ${isBeginner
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

        <div className="flex items-center gap-4 text-xs text-zinc-500">
          {issue.updated_at && (
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5" />
              {formatDate(issue.updated_at)}
            </span>
          )}
          <span className="inline-flex items-center gap-1 font-mono">
            <MessageSquare className="h-3.5 w-3.5" />
            {issue.comments ?? 0}
          </span>
        </div>
      </div>
    </article>
  )
}
