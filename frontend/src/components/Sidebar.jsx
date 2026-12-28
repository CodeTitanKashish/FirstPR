import { useState } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  Search,
  CircleDot,
  FolderGit2,
  Bookmark,
  FileCode2,
  ShieldCheck,
  GitPullRequest,
  Home,
  X,
  LogOut,
  LogIn,
  UserPlus,
} from 'lucide-react'
import Logo from './Logo'
import Button from './Button'
import { useAuth } from '../context/AuthContext'

const NAV_GROUPS = [
  {
    label: 'Discover',
    items: [
      { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
      { label: 'Explore', to: '/explore', icon: Search },
      { label: 'Discover Issues', to: '/issues', icon: CircleDot },
    ],
  },
  {
    label: 'My Workspace',
    items: [
      { label: 'Saved Repositories', to: '/saved', icon: FolderGit2 },
      { label: 'Bookmarked Issues', to: '/bookmarks', icon: Bookmark },
    ],
  },
  {
    label: 'Contribution Flow',
    items: [
      { label: 'Code Suggestions', to: '/suggestions', icon: FileCode2 },
      { label: 'Contributions', to: '/contributions', icon: ShieldCheck },
      { label: 'Pull Requests', to: '/pull-requests', icon: GitPullRequest },
    ],
  },
]

function SidebarContent({ onNavigate }) {
  const { user, isAuthenticated, loading, logout } = useAuth()
  const [signingOut, setSigningOut] = useState(false)
  const navigate = useNavigate()

  const handleLogout = async () => {
    setSigningOut(true)
    try {
      await logout()
      if (onNavigate) onNavigate()
      navigate('/')
    } catch {
      // Keep current state if backend logout fails.
    } finally {
      setSigningOut(false)
    }
  }

  return (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="flex h-16 items-center justify-between border-b border-white/[0.07] px-5">
          <Logo />
          {onNavigate && (
            <button
              type="button"
              onClick={onNavigate}
              className="lg:hidden rounded-md p-1.5 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
              aria-label="Close sidebar"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <nav className="p-3 space-y-5" aria-label="Workspace navigation">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="space-y-1">
              <p className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-zinc-500">
                {group.label}
              </p>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      [
                        'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                        isActive
                          ? 'bg-emerald-500/12 text-emerald-300 border border-emerald-500/25'
                          : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100 border border-transparent',
                      ].join(' ')
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    {item.label}
                  </NavLink>
                )
              })}
            </div>
          ))}

          <div className="pt-2 border-t border-white/[0.06]">
            <NavLink
              to="/"
              onClick={onNavigate}
              className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100 transition-colors border border-transparent"
            >
              <Home className="h-4 w-4 shrink-0" />
              Back to Home
            </NavLink>
          </div>
        </nav>
      </div>

      <div className="border-t border-white/[0.07] p-4">
        {loading ? (
          <div className="h-24 rounded-xl border border-white/[0.06] bg-zinc-900/50 animate-pulse" />
        ) : isAuthenticated ? (
          <div className="rounded-xl border border-white/[0.08] bg-zinc-900/60 p-3">
            <p className="text-sm font-medium text-zinc-100 truncate">
              {user.full_name}
            </p>
            <p className="text-xs text-zinc-400 truncate mt-0.5">{user.email}</p>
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
        ) : (
          <div className="rounded-xl border border-white/[0.08] bg-zinc-900/60 p-3 space-y-2.5">
            <div>
              <p className="text-xs font-medium text-zinc-200">Guest mode</p>
              <p className="mt-0.5 text-[11px] leading-relaxed text-zinc-500">
                Sign in to save repos and track your workspace.
              </p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Button variant="primary" size="sm" to="/signup" onClick={onNavigate} className="w-full">
                <UserPlus className="h-3.5 w-3.5" />
                Join Free
              </Button>
              <Button variant="secondary" size="sm" to="/login" onClick={onNavigate} className="w-full">
                <LogIn className="h-3.5 w-3.5" />
                Sign In
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default function Sidebar({ mobileOpen, onClose }) {
  return (
    <>
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:flex lg:w-64 lg:flex-col border-r border-white/[0.07] bg-[#0b0b0e]">
        <SidebarContent />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={onClose}
            aria-hidden="true"
          />
          <aside className="relative flex w-64 max-w-[80vw] flex-col bg-[#0b0b0e] border-r border-white/[0.08] shadow-2xl">
            <SidebarContent onNavigate={onClose} />
          </aside>
        </div>
      )}
    </>
  )
}
