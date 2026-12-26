import { useState, useMemo } from 'react'
import {
  Folder,
  FileCode2,
  Lock,
  AlertTriangle,
  Search,
  ChevronRight,
  Check,
  X,
  RotateCw,
} from 'lucide-react'
import Button from './Button'

function formatBytes(bytes) {
  if (typeof bytes !== 'number') return '—'
  if (bytes < 1024) return `${bytes} B`
  return `${(bytes / 1024).toFixed(1)} KB`
}

export default function RepoFilePicker({
  tree,
  loading = false,
  error = '',
  selectedPaths = [],
  onChangeSelected,
  onRetry,
  maxFiles = 3,
}) {
  const [currentDir, setCurrentDir] = useState('')
  const [searchTerm, setSearchTerm] = useState('')

  const entries = useMemo(() => tree?.entries || [], [tree])

  // Build immediate children of currentDir (or filtered across all entries when searching).
  const visibleEntries = useMemo(() => {
    const cleanSearch = searchTerm.trim().toLowerCase()
    if (cleanSearch) {
      return entries
        .filter(
          (item) =>
            item.entry_type !== 'dir' &&
            item.path.toLowerCase().includes(cleanSearch)
        )
        .slice(0, 100)
    }

    const prefix = currentDir ? `${currentDir}/` : ''
    const children = entries.filter((item) => {
      if (currentDir && !item.path.startsWith(prefix)) return false
      const rest = currentDir ? item.path.slice(prefix.length) : item.path
      return Boolean(rest) && !rest.includes('/')
    })

    // Sort directories first, then alphabetically by name.
    return [...children].sort((a, b) => {
      if (a.entry_type === 'dir' && b.entry_type !== 'dir') return -1
      if (a.entry_type !== 'dir' && b.entry_type === 'dir') return 1
      return a.name.localeCompare(b.name)
    })
  }, [entries, currentDir, searchTerm])

  const breadcrumbs = useMemo(() => {
    if (!currentDir) return []
    const parts = currentDir.split('/')
    return parts.map((part, idx) => ({
      label: part,
      path: parts.slice(0, idx + 1).join('/'),
    }))
  }, [currentDir])

  const toggleFile = (path) => {
    if (selectedPaths.includes(path)) {
      onChangeSelected(selectedPaths.filter((p) => p !== path))
      return
    }
    if (selectedPaths.length >= maxFiles) {
      return
    }
    onChangeSelected([...selectedPaths, path])
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-white/[0.08] bg-[#0f0f12] p-5 space-y-3" role="status">
        <div className="flex items-center gap-2.5 text-sm text-zinc-300">
          <span className="h-4 w-4 rounded-full border-2 border-zinc-700 border-t-emerald-400 animate-spin" />
          <span>Loading repository file tree from GitHub…</span>
        </div>
        <div className="space-y-2 animate-pulse">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-9 rounded-lg bg-zinc-900/80 border border-white/[0.05]" />
          ))}
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div role="alert" className="rounded-xl border border-red-500/25 bg-red-500/[0.07] p-5">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 shrink-0 text-red-400 mt-0.5" />
          <div className="flex-1">
            <p className="text-sm font-medium text-red-200">Unable to load repository tree</p>
            <p className="mt-1 text-xs text-red-200/85 leading-relaxed">{error}</p>
            {onRetry && (
              <div className="mt-3">
                <Button variant="secondary" size="sm" onClick={onRetry}>
                  <RotateCw className="h-3.5 w-3.5" />
                  Retry
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>
    )
  }

  if (!tree) {
    return null
  }

  const limitReached = selectedPaths.length >= maxFiles

  return (
    <div className="rounded-xl border border-white/[0.08] bg-[#0f0f12] overflow-hidden">
      {/* Header + commit SHA */}
      <div className="border-b border-white/[0.07] bg-zinc-900/40 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <span className="font-medium text-zinc-200">Select Files ({selectedPaths.length}/{maxFiles})</span>
          <span className="text-zinc-600">·</span>
          <span className="font-mono text-zinc-400">
            commit <span className="text-emerald-300">{tree.commit_sha.slice(0, 7)}</span>
          </span>
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-zinc-500" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Filter file paths…"
            aria-label="Filter repository files"
            className="h-8 w-full rounded-md border border-white/[0.09] bg-[#09090b] pl-8 pr-3 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/40 focus:outline-none"
          />
        </div>
      </div>

      {/* Truncated tree warning */}
      {tree.truncated && (
        <div className="border-b border-amber-500/20 bg-amber-500/[0.07] px-4 py-2.5 flex items-start gap-2 text-xs text-amber-200">
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
          <span>
            This repository tree is very large and was truncated by GitHub. Some nested files may not appear in this list.
          </span>
        </div>
      )}

      {/* Selected files bar */}
      {selectedPaths.length > 0 && (
        <div className="border-b border-white/[0.07] bg-emerald-500/[0.04] px-4 py-2.5 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-medium text-emerald-300">Selected:</span>
          {selectedPaths.map((path) => (
            <span
              key={path}
              className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs font-mono text-emerald-200"
            >
              <span className="truncate max-w-[220px]">{path}</span>
              <button
                type="button"
                onClick={() => toggleFile(path)}
                aria-label={`Remove ${path}`}
                className="text-emerald-300 hover:text-white cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

      {/* Folder breadcrumbs */}
      {!searchTerm && (
        <div className="border-b border-white/[0.06] px-4 py-2 flex flex-wrap items-center gap-1 text-xs font-mono">
          <button
            type="button"
            onClick={() => setCurrentDir('')}
            className={`rounded px-1.5 py-0.5 transition-colors cursor-pointer ${
              currentDir === '' ? 'text-emerald-300 bg-emerald-500/10' : 'text-zinc-400 hover:text-zinc-100'
            }`}
          >
            root
          </button>
          {breadcrumbs.map((crumb) => (
            <span key={crumb.path} className="inline-flex items-center gap-1">
              <ChevronRight className="h-3 w-3 text-zinc-600" />
              <button
                type="button"
                onClick={() => setCurrentDir(crumb.path)}
                className={`rounded px-1.5 py-0.5 transition-colors cursor-pointer ${
                  currentDir === crumb.path
                    ? 'text-emerald-300 bg-emerald-500/10'
                    : 'text-zinc-400 hover:text-zinc-100'
                }`}
              >
                {crumb.label}
              </button>
            </span>
          ))}
        </div>
      )}

      {/* File/folder list */}
      <div className="max-h-80 overflow-y-auto divide-y divide-white/[0.05]">
        {visibleEntries.length === 0 ? (
          <div className="px-4 py-8 text-center text-xs text-zinc-500">
            No matching files found in this view.
          </div>
        ) : (
          visibleEntries.map((entry) => {
            if (entry.entry_type === 'dir') {
              return (
                <button
                  key={entry.path}
                  type="button"
                  onClick={() => setCurrentDir(entry.path)}
                  className="w-full px-4 py-2.5 flex items-center justify-between gap-3 text-left hover:bg-white/[0.03] transition-colors cursor-pointer"
                >
                  <span className="inline-flex items-center gap-2.5 min-w-0">
                    <Folder className="h-4 w-4 shrink-0 text-amber-400/80" />
                    <span className="text-xs sm:text-sm font-mono text-zinc-200 truncate">
                      {entry.name}/
                    </span>
                  </span>
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
                </button>
              )
            }

            const isSelected = selectedPaths.includes(entry.path)
            const disabled = !entry.selectable || (!isSelected && limitReached)

            return (
              <button
                key={entry.path}
                type="button"
                disabled={disabled}
                onClick={() => entry.selectable && toggleFile(entry.path)}
                className={`w-full px-4 py-2.5 flex items-center justify-between gap-3 text-left transition-colors ${
                  isSelected
                    ? 'bg-emerald-500/[0.08]'
                    : entry.selectable
                    ? 'hover:bg-white/[0.03] cursor-pointer'
                    : 'opacity-55 cursor-not-allowed'
                }`}
              >
                <span className="inline-flex items-center gap-2.5 min-w-0 flex-1">
                  {entry.is_sensitive ? (
                    <Lock className="h-4 w-4 shrink-0 text-red-400" />
                  ) : (
                    <FileCode2
                      className={`h-4 w-4 shrink-0 ${
                        isSelected ? 'text-emerald-400' : 'text-zinc-500'
                      }`}
                    />
                  )}
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs sm:text-sm font-mono text-zinc-200 truncate">
                      {searchTerm ? entry.path : entry.name}
                    </span>
                    {!entry.selectable && entry.unavailable_reason && (
                      <span className="block text-[11px] text-zinc-500 truncate">
                        {entry.unavailable_reason}
                      </span>
                    )}
                  </span>
                </span>

                <span className="flex items-center gap-2.5 shrink-0">
                  <span className="text-[11px] font-mono text-zinc-500">
                    {formatBytes(entry.size_bytes)}
                  </span>
                  {entry.selectable ? (
                    <span
                      className={`flex h-4.5 w-4.5 items-center justify-center rounded border ${
                        isSelected
                          ? 'border-emerald-400 bg-emerald-500 text-zinc-950'
                          : 'border-white/20 bg-zinc-900'
                      }`}
                    >
                      {isSelected && <Check className="h-3 w-3 stroke-[2.5]" />}
                    </span>
                  ) : (
                    <span className="rounded border border-white/[0.08] bg-zinc-900 px-1.5 py-0.5 text-[10px] font-mono text-zinc-500">
                      Blocked
                    </span>
                  )}
                </span>
              </button>
            )
          })
        )}
      </div>
    </div>
  )
}
