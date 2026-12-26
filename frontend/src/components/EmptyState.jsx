export default function EmptyState({ icon: Icon, title, description, action, className = '' }) {
  return (
    <div
      className={`rounded-2xl border border-dashed border-white/[0.12] bg-[#0f0f12]/80 px-6 py-14 text-center ${className}`}
    >
      {Icon && (
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-white/[0.09] bg-zinc-900 text-zinc-300 ring-4 ring-white/[0.02]">
          <Icon className="h-5 w-5" />
        </div>
      )}
      <h3 className="mt-5 text-base font-semibold tracking-tight text-zinc-100">
        {title}
      </h3>
      {description && (
        <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-zinc-400">
          {description}
        </p>
      )}
      {action && <div className="mt-6 flex justify-center">{action}</div>}
    </div>
  )
}
