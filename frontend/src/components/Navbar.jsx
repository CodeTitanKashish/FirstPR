import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Menu, X, ArrowRight, LogOut } from 'lucide-react'
import Logo from './Logo'
import Button from './Button'
import AccountMenu from './AccountMenu'
import { useAuth } from '../context/AuthContext'

const NAV_LINKS = [
  { label: 'Features', href: '/#features' },
  { label: 'How It Works', href: '/#how-it-works' },
  { label: 'Explore', to: '/explore' },
  { label: 'Issues', to: '/issues' },
]

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const { user, isAuthenticated, loading, logout } = useAuth()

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
    <header className="sticky top-0 z-40 border-b border-white/[0.07] bg-[#09090b]/80 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Logo />

        {/* Desktop nav */}
        <nav className="hidden md:flex items-center gap-1" aria-label="Main navigation">
          {NAV_LINKS.map((item) =>
            item.to ? (
              <Link
                key={item.label}
                to={item.to}
                className={`px-3 py-1.5 rounded-md text-sm transition-colors ${location.pathname === item.to
                  ? 'text-white bg-white/[0.06]'
                  : 'text-zinc-400 hover:text-zinc-100'
                  }`}
              >
                {item.label}
              </Link>
            ) : (
              <a
                key={item.label}
                href={item.href}
                className="px-3 py-1.5 rounded-md text-sm text-zinc-400 hover:text-zinc-100 transition-colors"
              >
                {item.label}
              </a>
            )
          )}
        </nav>

        {/* Desktop auth / account actions */}
        <div className="hidden md:flex items-center gap-2.5 min-w-[180px] justify-end">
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
                Get Started
                <ArrowRight className="h-3.5 w-3.5" />
              </Button>
            </>
          )}
        </div>

        {/* Mobile menu button */}
        <button
          type="button"
          className="md:hidden inline-flex h-9 w-9 items-center justify-center rounded-md border border-white/10 text-zinc-300 hover:bg-white/[0.06] transition-colors"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label="Toggle navigation menu"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="md:hidden border-t border-white/[0.07] bg-[#0c0c0f] px-4 py-4 space-y-2">
          {NAV_LINKS.map((item) =>
            item.to ? (
              <Link
                key={item.label}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className="block rounded-md px-3 py-2 text-sm text-zinc-300 hover:bg-white/[0.05] hover:text-white"
              >
                {item.label}
              </Link>
            ) : (
              <a
                key={item.label}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="block rounded-md px-3 py-2 text-sm text-zinc-300 hover:bg-white/[0.05] hover:text-white"
              >
                {item.label}
              </a>
            )
          )}

          <div className="pt-2 border-t border-white/[0.07] flex flex-col gap-2">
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
                  to="/dashboard"
                  onClick={() => setMobileOpen(false)}
                >
                  Dashboard
                </Button>
                <Button variant="outline" size="sm" onClick={handleMobileLogout} disabled={signingOut}>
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
                  Get Started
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
