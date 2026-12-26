import { Link } from 'react-router-dom'

const VARIANTS = {
  primary:
    'bg-emerald-500 text-zinc-950 hover:bg-emerald-400 border border-emerald-400/20 shadow-[0_0_0_1px_rgba(16,185,129,0.2)] font-medium',
  secondary:
    'bg-zinc-900 text-zinc-100 hover:bg-zinc-800 border border-white/10 hover:border-white/20 font-medium',
  outline:
    'bg-transparent text-zinc-200 hover:text-white border border-white/12 hover:border-white/25 hover:bg-white/[0.04] font-medium',
  ghost:
    'bg-transparent text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.05] border border-transparent font-medium',
}

const SIZES = {
  sm: 'h-8 px-3 text-xs rounded-md gap-1.5',
  md: 'h-10 px-4 text-sm rounded-lg gap-2',
  lg: 'h-11 px-5 text-sm rounded-lg gap-2',
}

export default function Button({
  children,
  variant = 'primary',
  size = 'md',
  to,
  href,
  className = '',
  disabled = false,
  type = 'button',
  ...props
}) {
  const classes = [
    'inline-flex items-center justify-center whitespace-nowrap transition-all duration-150 cursor-pointer',
    'focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/60 focus-visible:ring-offset-2 focus-visible:ring-offset-[#09090b]',
    'disabled:opacity-50 disabled:cursor-not-allowed',
    VARIANTS[variant] || VARIANTS.primary,
    SIZES[size] || SIZES.md,
    className,
  ].join(' ')

  if (to) {
    return (
      <Link to={to} className={classes} {...props}>
        {children}
      </Link>
    )
  }

  if (href) {
    return (
      <a href={href} className={classes} {...props}>
        {children}
      </a>
    )
  }

  return (
    <button type={type} className={classes} disabled={disabled} {...props}>
      {children}
    </button>
  )
}
