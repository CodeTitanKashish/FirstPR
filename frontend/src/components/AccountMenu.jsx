import { useState, useRef, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ChevronDown,
  LayoutDashboard,
  Search,
  CircleDot,
  FolderGit2,
  Bookmark,
  FileCode2,
  ShieldCheck,
  LogOut,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

function getInitials(name) {
  if (!name) return 'U'
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export default function AccountMenu({ align = 'right' }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const menuRef = useRef(null)

  useEffect(() => {
    function handleOutsideClick(event) {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutsideClick)
    return () => document.removeEventListener('mousedown', handleOutsideClick)
  }, [])

  if (!user) return null

  const handleLogout = async () => {
    setSigningOut(true)
    try {
      await logout()
      setOpen(false)
      navigate('/')
    } catch {
      // Keep menu open and user signed in if backend logout fails.
    } finally {
      setSigningOut(false)
    }
  }

  return (
    <div className="relative" ref={menuRef}>
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center gap-2 rounded-lg border border-white/10 bg-zinc-900/90 px-2.5 py-1.5 text-sm text-zinc-200 hover:border-white/20 hover:bg-zinc-800/90 transition-colors cursor-pointer"
        aria-expanded={open}
        aria-haspopup="menu"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-md bg-emerald-500/15 border border-emerald-500/30 text-[11px] font-semibold text-emerald-300">
          {getInitials(user.full_name)}
        </span>
        <span className="max-w-[120px] truncate text-xs font-medium">
          {user.full_name}
        </span>
        <ChevronDown className="h-3.5 w-3.5 text-zinc-400" />
      </button>

      {open && (
        <div
          role="menu"
          className={`absolute ${align === 'right' ? 'right-0' : 'left-0'
            } mt-2 w-60 rounded-xl border border-white/[0.1] bg-[#111114] p-1.5 shadow-2xl z-50`}
        >
          <div className="px-3 py-2.5 border-b border-white/[0.07]">
            <p className="text-sm font-semibold text-zinc-100 truncate">
              {user.full_name}
            </p>
            <p className="text-xs text-zinc-400 truncate mt-0.5">{user.email}</p>
          </div>

          <div className="py-1 space-y-0.5">
            {user.role === 'owner' ? (
              <Link
                to="/owner"
                onClick={() => setOpen(false)}
                className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-amber-300 hover:bg-amber-500/10 transition-colors"
              >
                <ShieldCheck className="h-3.5 w-3.5 text-amber-400" />
                Owner Console
              </Link>
            ) : (
              <>
                <Link
                  to="/dashboard"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <LayoutDashboard className="h-3.5 w-3.5 text-zinc-400" />
                  Dashboard
                </Link>
                <Link
                  to="/explore"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <Search className="h-3.5 w-3.5 text-zinc-400" />
                  Explore Repositories
                </Link>
                <Link
                  to="/issues"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <CircleDot className="h-3.5 w-3.5 text-zinc-400" />
                  Discover Issues
                </Link>
                <Link
                  to="/saved"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <FolderGit2 className="h-3.5 w-3.5 text-zinc-400" />
                  Saved Repositories
                </Link>
                <Link
                  to="/bookmarks"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <Bookmark className="h-3.5 w-3.5 text-zinc-400" />
                  Bookmarked Issues
                </Link>
                <Link
                  to="/suggestions"
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white transition-colors"
                >
                  <FileCode2 className="h-3.5 w-3.5 text-zinc-400" />
                  Code Suggestions
                </Link>
              </>
            )}
          </div>

          <div className="pt-1 border-t border-white/[0.07]">
            <button
              type="button"
              onClick={handleLogout}
              disabled={signingOut}
              className="w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-red-300 hover:bg-red-500/10 hover:text-red-200 transition-colors disabled:opacity-50 cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
              {signingOut ? 'Signing out…' : 'Sign Out'}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
