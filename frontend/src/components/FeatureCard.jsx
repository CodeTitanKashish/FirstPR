export default function FeatureCard({ icon: Icon, title, description, badge, className = '' }) {
  return (
    <div
      className={`group relative flex h-full flex-col rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-7 transition-all duration-200 hover:border-white/[0.16] hover:bg-[#131317] ${className}`}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-white/[0.09] bg-zinc-900 text-emerald-400 group-hover:border-emerald-500/30 transition-colors">
          {Icon && <Icon className="h-5 w-5" />}
        </div>
        {badge && (
          <span
            className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-1 text-[11px] font-medium border ${
              badge === 'Available'
                ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                : 'border-white/10 bg-white/[0.04] text-zinc-400'
            }`}
          >
            {badge}
          </span>
        )}
      </div>

      <h3 className="mt-5 text-lg font-semibold tracking-tight text-zinc-100">
        {title}
      </h3>
      <p className="mt-2.5 text-[15px] leading-relaxed text-zinc-400">{description}</p>
    </div>
  )
}
