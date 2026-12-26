export default function LoadingState({ label = 'Loading data…', count = 3 }) {
  return (
    <div className="space-y-4" role="status" aria-live="polite">
      <div className="flex items-center gap-2.5 text-sm text-zinc-400">
        <span className="h-4 w-4 rounded-full border-2 border-zinc-700 border-t-emerald-400 animate-spin" />
        <span>{label}</span>
      </div>

      <div className="space-y-3">
        {Array.from({ length: count }).map((_, idx) => (
          <div
            key={idx}
            className="rounded-xl border border-white/[0.07] bg-[#0f0f12] p-5 animate-pulse"
          >
            <div className="h-3 w-28 rounded bg-zinc-800" />
            <div className="mt-3 h-5 w-2/3 rounded bg-zinc-800/90" />
            <div className="mt-2.5 h-3.5 w-full rounded bg-zinc-800/60" />
            <div className="mt-1.5 h-3.5 w-4/5 rounded bg-zinc-800/50" />
            <div className="mt-4 flex gap-2">
              <div className="h-5 w-20 rounded-full bg-zinc-800/70" />
              <div className="h-5 w-16 rounded-full bg-zinc-800/50" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
