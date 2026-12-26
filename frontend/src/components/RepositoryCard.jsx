import {
  Star,
  GitFork,
  CircleDot,
  GitBranch,
  ExternalLink,
  ArrowRight,
  Bookmark,
  BookmarkCheck,
} from 'lucide-react'
import Button from './Button'

function formatCount(value) {
  if (typeof value !== 'number') return '—'
  if (value >= 1000) return `${(value / 1000).toFixed(1)}k`
  return String(value)
}

export default function RepositoryCard({
  repo,
  savedEntry = null,
  onToggleSave,
  saving = false,
}) {
  const languages = repo.languages ? Object.entries(repo.languages) : []
  const totalBytes = languages.reduce((sum, [, bytes]) => sum + bytes, 0)
  const topLanguages = languages.slice(0, 5)
  const readmePreview = repo.readme
    ? repo.readme.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim().slice(0, 260)
    : null
  const isSaved = Boolean(savedEntry)

  return (
    <article className="rounded-xl border border-white/[0.09] bg-[#0f0f12] p-6 transition-colors hover:border-white/[0.15]">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-400">
            <span>{repo.owner}</span>
            <span className="text-zinc-600">/</span>
          </div>
          <h2 className="mt-0.5 text-xl font-semibold tracking-tight text-zinc-100 truncate">
            {repo.name}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-zinc-400 max-w-2xl">
            {repo.description || 'No description provided for this repository.'}
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {onToggleSave && (
            <Button
              variant={isSaved ? 'secondary' : 'outline'}
              size="sm"
              onClick={() => onToggleSave(repo, savedEntry)}
              disabled={saving}
              className={
                isSaved
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15'
                  : ''
              }
            >
              {isSaved ? (
                <BookmarkCheck className="h-3.5 w-3.5 text-emerald-400" />
              ) : (
                <Bookmark className="h-3.5 w-3.5" />
              )}
              {saving ? 'Updating…' : isSaved ? 'Saved' : 'Save Repository'}
            </Button>
          )}
          {repo.html_url && (
            <Button
              variant="secondary"
              size="sm"
              href={repo.html_url}
              target="_blank"
              rel="noreferrer"
            >
              GitHub
              <ExternalLink className="h-3.5 w-3.5" />
            </Button>
          )}
          <Button
            variant="primary"
            size="sm"
            to={`/issues?repo=${encodeURIComponent(`${repo.owner}/${repo.name}`)}`}
          >
            Discover Issues
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Key metrics */}
      <div className="mt-5 grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="rounded-lg border border-white/[0.06] bg-zinc-900/50 px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-xs text-zinc-500">
            <Star className="h-3.5 w-3.5 text-amber-400/90" />
            Stars
          </div>
          <p className="mt-1 text-base font-semibold text-zinc-100 font-mono">
            {formatCount(repo.stars)}
          </p>
        </div>

        <div className="rounded-lg border border-white/[0.06] bg-zinc-900/50 px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-xs text-zinc-500">
            <GitFork className="h-3.5 w-3.5 text-zinc-400" />
            Forks
          </div>
          <p className="mt-1 text-base font-semibold text-zinc-100 font-mono">
            {formatCount(repo.forks)}
          </p>
        </div>

        <div className="rounded-lg border border-white/[0.06] bg-zinc-900/50 px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-xs text-zinc-500">
            <CircleDot className="h-3.5 w-3.5 text-emerald-400" />
            Open Issues
          </div>
          <p className="mt-1 text-base font-semibold text-zinc-100 font-mono">
            {formatCount(repo.open_issues_count)}
          </p>
        </div>

        <div className="rounded-lg border border-white/[0.06] bg-zinc-900/50 px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-xs text-zinc-500">
            <GitBranch className="h-3.5 w-3.5 text-zinc-400" />
            Default Branch
          </div>
          <p className="mt-1 text-sm font-medium text-zinc-100 font-mono truncate">
            {repo.default_branch || '—'}
          </p>
        </div>
      </div>

      {/* Languages */}
      {topLanguages.length > 0 && (
        <div className="mt-5">
          <p className="text-xs font-medium text-zinc-500 mb-2">Languages</p>
          <div className="flex flex-wrap gap-2">
            {topLanguages.map(([lang, bytes]) => {
              const pct = totalBytes > 0 ? ((bytes / totalBytes) * 100).toFixed(1) : null
              return (
                <span
                  key={lang}
                  className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-white/[0.03] px-2.5 py-1 text-xs text-zinc-300"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  <span>{lang}</span>
                  {pct && <span className="text-zinc-500 font-mono">{pct}%</span>}
                </span>
              )
            })}
          </div>
        </div>
      )}

      {/* README snippet */}
      {readmePreview && (
        <div className="mt-5 rounded-lg border border-white/[0.06] bg-[#09090b] p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 mb-1.5">
            README Preview
          </p>
          <p className="text-xs leading-relaxed text-zinc-400">
            {readmePreview}
            {repo.readme.length > 260 ? '…' : ''}
          </p>
        </div>
      )}
    </article>
  )
}
