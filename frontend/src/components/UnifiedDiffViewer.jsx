import { useState, useMemo } from 'react'

function parseUnifiedDiff(diffText) {
  if (!diffText) return []
  const lines = diffText.split('\n')
  const rows = []
  let oldLine = 0
  let newLine = 0

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    if (i === lines.length - 1 && line === '') continue

    if (line.startsWith('--- ') || line.startsWith('+++ ')) {
      rows.push({ type: 'header', oldNum: '', newNum: '', text: line })
    } else if (line.startsWith('@@')) {
      const match = /@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line)
      if (match) {
        oldLine = Number(match[1])
        newLine = Number(match[2])
      }
      rows.push({ type: 'hunk', oldNum: '…', newNum: '…', text: line })
    } else if (line.startsWith('+')) {
      rows.push({ type: 'add', oldNum: '', newNum: String(newLine), text: line })
      newLine += 1
    } else if (line.startsWith('-')) {
      rows.push({ type: 'del', oldNum: String(oldLine), newNum: '', text: line })
      oldLine += 1
    } else {
      rows.push({
        type: 'context',
        oldNum: String(oldLine),
        newNum: String(newLine),
        text: line,
      })
      oldLine += 1
      newLine += 1
    }
  }
  return rows
}

function CodeBlock({ content, emptyLabel }) {
  if (content === null || content === undefined) {
    return (
      <div className="px-4 py-6 text-xs text-zinc-500 font-mono">{emptyLabel}</div>
    )
  }
  const lines = content.split('\n')
  return (
    <div className="overflow-x-auto max-h-96 overflow-y-auto bg-[#09090b]">
      <table className="w-full border-collapse font-mono text-xs leading-5">
        <tbody>
          {lines.map((line, idx) => (
            <tr key={idx} className="hover:bg-white/[0.02]">
              <td className="w-12 select-none border-r border-white/[0.06] px-2.5 py-0.5 text-right text-zinc-600">
                {idx + 1}
              </td>
              <td className="px-3 py-0.5 whitespace-pre text-zinc-200">{line}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function UnifiedDiffViewer({
  unifiedDiff,
  originalContent,
  proposedContent,
  changeType = 'modify',
}) {
  const [activeTab, setActiveTab] = useState('diff')
  const diffRows = useMemo(() => parseUnifiedDiff(unifiedDiff), [unifiedDiff])

  return (
    <div className="rounded-xl border border-white/[0.08] bg-[#09090b] overflow-hidden">
      {/* View switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] bg-zinc-900/50 px-3 py-2">
        <div className="inline-flex rounded-lg border border-white/[0.07] bg-[#09090b] p-0.5 text-xs">
          {[
            { id: 'diff', label: 'Unified Diff' },
            { id: 'original', label: 'Original' },
            { id: 'proposed', label: 'Proposed' },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                activeTab === tab.id
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <span className="text-[11px] font-mono text-zinc-500">
          Read-only preview · Plain text
        </span>
      </div>

      {activeTab === 'diff' && (
        <div className="overflow-x-auto max-h-96 overflow-y-auto">
          {diffRows.length === 0 ? (
            <p className="px-4 py-6 text-xs font-mono text-zinc-500">
              No diff lines available.
            </p>
          ) : (
            <table className="w-full border-collapse font-mono text-xs leading-5">
              <tbody>
                {diffRows.map((row, idx) => {
                  let rowClass = 'text-zinc-300'
                  if (row.type === 'add') {
                    rowClass = 'bg-emerald-500/[0.11] text-emerald-200'
                  } else if (row.type === 'del') {
                    rowClass = 'bg-red-500/[0.12] text-red-200'
                  } else if (row.type === 'hunk') {
                    rowClass = 'bg-sky-500/[0.08] text-sky-300'
                  } else if (row.type === 'header') {
                    rowClass = 'bg-zinc-900/80 text-zinc-400 font-semibold'
                  }

                  return (
                    <tr key={idx} className={rowClass}>
                      <td className="w-10 select-none border-r border-white/[0.06] px-2 py-0.5 text-right text-zinc-600">
                        {row.oldNum}
                      </td>
                      <td className="w-10 select-none border-r border-white/[0.06] px-2 py-0.5 text-right text-zinc-600">
                        {row.newNum}
                      </td>
                      <td className="px-3 py-0.5 whitespace-pre">{row.text}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      )}

      {activeTab === 'original' && (
        <CodeBlock
          content={originalContent}
          emptyLabel={
            changeType === 'create'
              ? 'New file — did not exist at the base commit.'
              : 'No original content available.'
          }
        />
      )}

      {activeTab === 'proposed' && (
        <CodeBlock
          content={proposedContent}
          emptyLabel="No proposed content available."
        />
      )}
    </div>
  )
}
