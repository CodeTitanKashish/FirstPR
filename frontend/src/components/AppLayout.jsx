import { useState } from 'react'
import { Menu } from 'lucide-react'
import Sidebar from './Sidebar'
import Logo from './Logo'

export default function AppLayout({ eyebrow, title, subtitle, children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#09090b] text-zinc-100">
      <Sidebar mobileOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div className="lg:pl-64 flex flex-col min-h-screen">
        {/* Mobile top bar */}
        <header className="sticky top-0 z-30 flex h-15 items-center justify-between border-b border-white/[0.07] bg-[#09090b]/90 px-4 backdrop-blur-xl lg:hidden">
          <Logo />
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-white/10 text-zinc-300 hover:bg-white/[0.05] transition-colors"
            aria-label="Open navigation menu"
          >
            <Menu className="h-4 w-4" />
          </button>
        </header>

        <main className="flex-1 mx-auto w-full max-w-6xl px-4 sm:px-6 lg:px-10 py-8 sm:py-10 lg:py-12">
          {(eyebrow || title || subtitle) && (
            <div className="mb-8 sm:mb-10 pb-6 border-b border-white/[0.06]">
              {eyebrow && (
                <p className="text-xs font-mono uppercase tracking-widest text-emerald-400 mb-2">
                  {eyebrow}
                </p>
              )}
              {title && (
                <h1 className="text-2xl sm:text-3xl lg:text-[2rem] font-semibold tracking-tight text-zinc-50">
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
