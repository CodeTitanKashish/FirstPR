import { Link } from 'react-router-dom'

export default function Logo({ className = '', showText = true }) {
  return (
    <Link
      to="/"
      className={`inline-flex items-center gap-2.5 group focus:outline-none ${className}`}
      aria-label="FirstPR Home"
    >
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-zinc-900 border border-white/10 shadow-sm group-hover:border-emerald-500/40 transition-colors">
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="text-emerald-400"
        >
          <circle cx="6" cy="6" r="2.5" />
          <circle cx="18" cy="18" r="2.5" />
          <circle cx="18" cy="6" r="2.5" />
          <path d="M6 8.5V19" />
          <path d="M18 8.5V15.5" />
          <path d="M15.5 6H11a2.5 2.5 0 0 0-2.5 2.5V12" />
        </svg>
      </span>
      {showText && (
        <span className="text-[15px] font-semibold tracking-tight text-zinc-100">
          First<span className="text-emerald-400">PR</span>
        </span>
      )}
    </Link>
  )
}
