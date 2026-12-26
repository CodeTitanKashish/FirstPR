import { Link } from 'react-router-dom'
import Logo from './Logo'

export default function Footer() {
  return (
    <footer className="border-t border-white/[0.07] bg-[#09090b]">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-14">
        <div className="grid grid-cols-1 gap-8 md:grid-cols-4">
          <div className="md:col-span-2">
            <Logo />
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-zinc-400">
              Your first step into open source. Explore public GitHub repositories,
              discover beginner-friendly issues, and build confidence with your first PR.
            </p>
            <p className="mt-4 text-xs font-mono text-zinc-500">
              Built by team <span className="text-zinc-300">APEX_HAYES</span>
            </p>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Product
            </h3>
            <ul className="mt-3 space-y-2.5 text-sm text-zinc-400">
              <li>
                <Link to="/dashboard" className="hover:text-zinc-100 transition-colors">
                  Dashboard
                </Link>
              </li>
              <li>
                <Link to="/explore" className="hover:text-zinc-100 transition-colors">
                  Repository Explorer
                </Link>
              </li>
              <li>
                <Link to="/issues" className="hover:text-zinc-100 transition-colors">
                  Issue Discovery
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Resources
            </h3>
            <ul className="mt-3 space-y-2.5 text-sm text-zinc-400">
              <li>
                <a href="/#features" className="hover:text-zinc-100 transition-colors">
                  Features
                </a>
              </li>
              <li>
                <a href="/#how-it-works" className="hover:text-zinc-100 transition-colors">
                  How It Works
                </a>
              </li>
              <li>
                <a
                  href="https://docs.github.com/en/get-started/exploring-projects-on-github/finding-ways-to-contribute-to-open-source-on-github"
                  target="_blank"
                  rel="noreferrer"
                  className="hover:text-zinc-100 transition-colors"
                >
                  Open Source Guide
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-10 pt-6 border-t border-white/[0.06] flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-zinc-500">
          <p>© {new Date().getFullYear()} FirstPR · APEX_HAYES. All rights reserved.</p>
          <p>Read-only public GitHub API integration. No personal credentials stored.</p>
        </div>
      </div>
    </footer>
  )
}
