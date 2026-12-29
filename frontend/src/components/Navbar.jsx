import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Menu, X, ArrowRight, LogOut, Search } from 'lucide-react'
import Logo from './Logo'
import Button from './Button'
import AccountMenu from './AccountMenu'
import { useAuth } from '../context/AuthContext'
import { parseRepoInput } from '../services/api'

const NAV_LINKS = [
  { label: 'Explore', to: '/explore' },
  { label: 'Issues', to: '/issues' },
  { label: 'How It Works', href: '/#how-it-works' },
  { label: 'Benefits', href: '/#benefits' },
]

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const location = useLocation()
  const navigate = useNavigate()
  const { user, isAuthenticated, loading, logout } = useAuth()

  const handleSearch = (event) => {
    event.preventDefault()
    const raw = searchQuery.trim()
    if (!raw) {
      navigate('/explore')
      setMobileOpen(false)
      return
    }
    const parsed = parseRepoInput(raw)
    if (parsed) {
      navigate(`/explore?repo=${encodeURIComponent(`${parsed.owner}/${parsed.repo}`)}`)
    } else {
      navigate(`/explore?repo=${encodeURIComponent(raw)}`)
    }
    setSearchQuery('')
    setMobileOpen(false)
  }

  const handleMobileLogout = async () => {
    setSigningOut(true)
    try {
      await logout()
      setMobileOpen(false)
      navigate('/')
    } catch {
      // Keep user signed in visually if backend logout failed.
    } finally {
      setSigningOut(false)
    }
  }

  return (
    <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#09090b]/90 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6 min-w-0">
          <Logo />

          {/* Desktop nav */}
          <nav className="hidden lg:flex items-center gap-1" aria-label="Main navigation">
            {NAV_LINKS.map((item) =>
              item.to ? (
                <Link
                  key={item.label}
                  to={item.to}
                  className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                    location.pathname === item.to
                      ? 'text-white bg-white/[0.08]'
                      : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04]'
                  }`}
                >
                  {item.label}
                </Link>
              ) : (
                <a
                  key={item.label}
                  href={item.href}
                  className="px-3 py-1.5 rounded-lg text-sm font-medium text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04] transition-colors"
                >
                  {item.label}
                </a>
              )
            )}
          </nav>
        </div>

        {/* Desktop discovery search */}
        <form
          onSubmit={handleSearch}
          className="hidden md:flex flex-1 max-w-sm items-center relative"
          role="search"
          aria-label="Search GitHub repository"
        >
          <Search className="pointer-events-none absolute left-3 h-4 w-4 text-zinc-500" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search owner/repo…"
            className="h-9 w-full rounded-full border border-white/[0.1] bg-zinc-900/70 pl-9 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:bg-zinc-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/20 transition-all"
          />
        </form>

        {/* Desktop auth / account actions */}
        <div className="hidden md:flex items-center gap-2 shrink-0">
          {loading ? (
            <div className="h-8 w-28 rounded-lg bg-zinc-900 border border-white/[0.06] animate-pulse" />
          ) : isAuthenticated ? (
            <AccountMenu />
          ) : (
            <>
              <Button variant="ghost" size="sm" to="/login">
                Sign In
              </Button>
              <Button variant="primary" size="sm" to="/signup">
                Join Free
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </>
          )}
        </div>

        {/* Mobile menu button */}
        <button
          type="button"
          className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 text-zinc-300 hover:bg-white/[0.06] transition-colors"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label="Toggle navigation menu"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="md:hidden border-t border-white/[0.08] bg-[#0c0c0f] px-4 py-4 space-y-3">
          <form onSubmit={handleSearch} className="relative" role="search">
            <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search owner/repo…"
              className="h-10 w-full rounded-lg border border-white/[0.1] bg-zinc-900 pl-9 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none"
            />
          </form>

          <div className="space-y-1">
            {NAV_LINKS.map((item) =>
              item.to ? (
                <Link
                  key={item.label}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="block rounded-lg px-3 py-2 text-sm font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white"
                >
                  {item.label}
                </Link>
              ) : (
                <a
                  key={item.label}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className="block rounded-lg px-3 py-2 text-sm font-medium text-zinc-300 hover:bg-white/[0.05] hover:text-white"
                >
                  {item.label}
                </a>
              )
            )}
          </div>

          <div className="pt-3 border-t border-white/[0.07] flex flex-col gap-2">
            {isAuthenticated ? (
              <>
                <div className="px-3 py-2 rounded-lg bg-zinc-900/70 border border-white/[0.06]">
                  <p className="text-sm font-medium text-zinc-100 truncate">
                    {user.full_name}
                  </p>
                  <p className="text-xs text-zinc-400 truncate">{user.email}</p>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  to={user.role === 'owner' ? '/owner' : '/dashboard'}
                  onClick={() => setMobileOpen(false)}
                >
                  {user.role === 'owner' ? 'Owner Console' : 'Open Dashboard'}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleMobileLogout}
                  disabled={signingOut}
                >
                  <LogOut className="h-3.5 w-3.5" />
                  {signingOut ? 'Signing out…' : 'Sign Out'}
                </Button>
              </>
            ) : (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                >
                  Sign In
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  to="/signup"
                  onClick={() => setMobileOpen(false)}
                >
                  Join Free
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  )
}
