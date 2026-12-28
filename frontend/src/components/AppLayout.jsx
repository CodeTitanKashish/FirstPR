import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Menu, Search } from 'lucide-react'
import Sidebar from './Sidebar'
import Logo from './Logo'
import AccountMenu from './AccountMenu'
import Button from './Button'
import { useAuth } from '../context/AuthContext'
import { parseRepoInput } from '../services/api'

export default function AppLayout({ eyebrow, title, subtitle, children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [quickQuery, setQuickQuery] = useState('')
  const navigate = useNavigate()
  const { isAuthenticated, loading } = useAuth()

  const handleQuickSearch = (event) => {
    event.preventDefault()
    const raw = quickQuery.trim()
    if (!raw) {
      navigate('/explore')
      return
    }
    const parsed = parseRepoInput(raw)
    const slug = parsed ? `${parsed.owner}/${parsed.repo}` : raw
    navigate(`/explore?repo=${encodeURIComponent(slug)}`)
    setQuickQuery('')
  }

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#09090b] text-zinc-100">
      <Sidebar mobileOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div className="lg:pl-64 flex flex-col min-h-screen">
        {/* Sticky top header bar (mobile menu + desktop quick search & account) */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-white/[0.07] bg-[#09090b]/90 px-4 sm:px-6 lg:px-10 backdrop-blur-xl">
          <div className="flex items-center gap-3 lg:hidden">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 text-zinc-300 hover:bg-white/[0.05] transition-colors"
              aria-label="Open navigation menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <Logo />
          </div>

          <form
            onSubmit={handleQuickSearch}
            className="hidden lg:flex flex-1 max-w-md items-center relative"
            role="search"
            aria-label="Quick repository search"
          >
            <Search className="pointer-events-none absolute left-3 h-4 w-4 text-zinc-500" />
            <input
              type="text"
              value={quickQuery}
              onChange={(e) => setQuickQuery(e.target.value)}
              placeholder="Jump to owner/repo…"
              className="h-9 w-full rounded-full border border-white/[0.09] bg-zinc-900/70 pl-9 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:bg-zinc-900 focus:outline-none focus:ring-2 focus:ring-emerald-500/20 transition-all"
            />
          </form>

          <div className="flex items-center gap-2 shrink-0">
            {loading ? (
              <div className="h-8 w-24 rounded-lg bg-zinc-900 border border-white/[0.06] animate-pulse" />
            ) : isAuthenticated ? (
              <div className="hidden lg:block">
                <AccountMenu />
              </div>
            ) : (
              <div className="hidden sm:flex items-center gap-2">
                <Button variant="ghost" size="sm" to="/login">
                  Sign In
                </Button>
                <Button variant="primary" size="sm" to="/signup">
                  Join Free
                </Button>
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-10 py-8 sm:py-10">
          {(eyebrow || title || subtitle) && (
            <div className="mb-8 pb-6 border-b border-white/[0.07]">
              {eyebrow && (
                <p className="text-xs font-mono uppercase tracking-widest text-emerald-400 mb-2">
                  {eyebrow}
                </p>
              )}
              {title && (
                <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-zinc-50">
                  {title}
                </h1>
              )}
              {subtitle && (
                <p className="mt-2 text-sm sm:text-base leading-relaxed text-zinc-400 max-w-2xl">
                  {subtitle}
                </p>
              )}
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  )
}
