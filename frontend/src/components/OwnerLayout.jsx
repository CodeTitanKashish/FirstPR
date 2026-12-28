import { useState } from 'react'
import { NavLink, Link, useNavigate } from 'react-router-dom'
import {
  ShieldCheck,
  LayoutDashboard,
  Users,
  ScrollText,
  KeyRound,
  Activity,
  ArrowLeft,
  Menu,
  X,
  LogOut,
  Lock,
  LogIn,
} from 'lucide-react'
import Button from './Button'
import { useAuth } from '../context/AuthContext'

const OWNER_NAV = [
  { label: 'Overview', to: '/owner', icon: LayoutDashboard, end: true },
  { label: 'Users', to: '/owner/users', icon: Users },
  { label: 'Audit Logs', to: '/owner/audit', icon: ScrollText },
  { label: 'Security', to: '/owner/security', icon: KeyRound },
  { label: 'System', to: '/owner/system', icon: Activity },
]

function OwnerSidebarContent({ onNavigate }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [signingOut, setSigningOut] = useState(false)

  const handleLogout = async () => {
    setSigningOut(true)
    try {
      await logout()
      if (onNavigate) onNavigate()
      navigate('/')
    } finally {
      setSigningOut(false)
    }
  }

  return (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="flex h-16 items-center justify-between border-b border-white/[0.08] px-5">
          <Link to="/owner" onClick={onNavigate} className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-amber-500/30 bg-amber-500/10 text-amber-400">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div className="leading-tight">
              <p className="text-sm font-semibold text-zinc-100">FirstPR</p>
              <p className="text-[10px] font-mono uppercase tracking-wider text-amber-400">
                Owner Console
              </p>
            </div>
          </Link>
          {onNavigate && (
            <button
              type="button"
              onClick={onNavigate}
              className="lg:hidden rounded-md p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
              aria-label="Close owner menu"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1" aria-label="Owner navigation">
          <p className="px-3 pb-1.5 pt-2 text-[10px] font-semibold uppercase tracking-widest text-zinc-500">
            Administration
          </p>
          {OWNER_NAV.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  [
                    'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-amber-500/10 text-amber-300 border border-amber-500/25'
                      : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100 border border-transparent',
                  ].join(' ')
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </NavLink>
            )
          })}

          <div className="pt-4 mt-4 border-t border-white/[0.07]">
            <Link
              to="/dashboard"
              onClick={onNavigate}
              className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100 transition-colors"
            >
              <ArrowLeft className="h-4 w-4 shrink-0" />
              User Workspace
            </Link>
          </div>
        </nav>
      </div>

      <div className="border-t border-white/[0.08] p-4">
        {user && (
          <div className="rounded-xl border border-white/[0.08] bg-zinc-900/60 p-3">
            <p className="text-xs font-semibold text-zinc-100 truncate">{user.full_name}</p>
            <p className="text-[11px] text-zinc-400 truncate mt-0.5">{user.email}</p>
            <button
              type="button"
              onClick={handleLogout}
              disabled={signingOut}
              className="mt-3 w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-white/[0.08] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-zinc-300 hover:bg-red-500/10 hover:border-red-500/25 hover:text-red-300 transition-colors disabled:opacity-50 cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              {signingOut ? 'Signing out…' : 'Sign Out'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

export default function OwnerLayout({
  eyebrow = 'Owner Control Center',
  title,
  subtitle,
  allowUnverifiedOwner = false,
  children,
}) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { user, isAuthenticated, loading } = useAuth()

  if (loading) {
    return (
      <div className="min-h-screen bg-[#09090b] text-zinc-100 flex items-center justify-center">
        <div className="flex items-center gap-3 text-sm text-zinc-400">
          <span className="h-4 w-4 rounded-full border-2 border-zinc-700 border-t-amber-400 animate-spin" />
          Verifying owner session…
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return (
      <div className="min-h-screen bg-[#09090b] text-zinc-100 flex items-center justify-center px-4">
        <div className="max-w-md w-full rounded-2xl border border-white/[0.1] bg-[#0f0f12] p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-amber-500/25 bg-amber-500/10 text-amber-400">
            <LogIn className="h-5 w-5" />
          </div>
          <h1 className="mt-4 text-xl font-semibold text-zinc-50">Owner Sign-In Required</h1>
          <p className="mt-2 text-sm text-zinc-400">
            Please sign in with the sole owner account to access the Control Center.
          </p>
          <div className="mt-6 flex justify-center gap-2.5">
            <Button variant="primary" size="md" to="/login" state={{ from: '/owner' }}>
              Sign In
            </Button>
            <Button variant="secondary" size="md" to="/">
              Home
            </Button>
          </div>
        </div>
      </div>
    )
  }

  if (user.role !== 'owner') {
    return (
      <div className="min-h-screen bg-[#09090b] text-zinc-100 flex items-center justify-center px-4">
        <div className="max-w-md w-full rounded-2xl border border-red-500/25 bg-[#0f0f12] p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl border border-red-500/25 bg-red-500/10 text-red-400">
            <Lock className="h-5 w-5" />
          </div>
          <h1 className="mt-4 text-xl font-semibold text-zinc-50">Access Denied</h1>
          <p className="mt-2 text-sm text-zinc-400">
            The Owner Control Center is strictly restricted to the sole FirstPR owner account.
          </p>
          <div className="mt-6 flex justify-center gap-2.5">
            <Button variant="secondary" size="md" to="/dashboard">
              Return to Dashboard
            </Button>
          </div>
        </div>
      </div>
    )
  }

  const needsSetup = !user.email_verified || !user.mfa_enabled

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#09090b] text-zinc-100">
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-64 lg:flex-col border-r border-white/[0.08] bg-[#0b0b0e]">
        <OwnerSidebarContent />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative flex w-64 max-w-[80vw] flex-col border-r border-white/[0.08] bg-[#0b0b0e] shadow-2xl">
            <OwnerSidebarContent onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}

      <div className="lg:pl-64 flex flex-col min-h-screen">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-white/[0.07] bg-[#09090b]/90 px-4 sm:px-6 lg:px-10 backdrop-blur-xl">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 text-zinc-300 hover:bg-white/[0.05]"
              aria-label="Open owner navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/25 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-mono uppercase tracking-wider text-amber-300">
              <ShieldCheck className="h-3 w-3" />
              Exclusive Owner Authority
            </span>
          </div>

          <div className="flex items-center gap-2 text-xs font-mono">
            <span
              className={`rounded-full px-2.5 py-0.5 border ${
                user.email_verified
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
            >
              {user.email_verified ? 'Email Verified' : 'Email Unverified'}
            </span>
            <span
              className={`hidden sm:inline-flex rounded-full px-2.5 py-0.5 border ${
                user.mfa_enabled
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
            >
              {user.mfa_enabled ? 'MFA Active' : 'MFA Required'}
            </span>
          </div>
        </header>

        <main className="flex-1 mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-10 py-8 sm:py-10">
          {(eyebrow || title || subtitle) && (
            <div className="mb-8 pb-6 border-b border-white/[0.07]">
              <p className="text-xs font-mono uppercase tracking-widest text-amber-400 mb-2">
                {eyebrow}
              </p>
              {title && (
                <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-zinc-50">
                  {title}
                </h1>
              )}
              {subtitle && (
                <p className="mt-2 text-sm sm:text-base text-zinc-400 max-w-2xl">{subtitle}</p>
              )}
            </div>
          )}

          {needsSetup && !allowUnverifiedOwner ? (
            <div className="rounded-2xl border border-amber-500/25 bg-amber-500/[0.06] p-6 sm:p-8">
              <div className="flex items-start gap-3">
                <KeyRound className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
                <div>
                  <h2 className="text-base font-semibold text-amber-100">
                    Complete owner security setup first
                  </h2>
                  <p className="mt-1.5 text-sm text-amber-200/85 max-w-xl">
                    Protected owner endpoints enforce both a verified email address and active
                    TOTP MFA on the backend. Finish setup in Security settings to unlock this view.
                  </p>
                  <div className="mt-4">
                    <Button variant="primary" size="sm" to="/owner/security">
                      Open Security Setup
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  )
}
