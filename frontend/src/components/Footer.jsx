import { Link } from 'react-router-dom'
import Logo from './Logo'

export default function Footer() {
  return (
    <footer className="border-t border-white/[0.08] bg-[#0b0b0e]">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-14">
        <div className="grid grid-cols-1 gap-10 sm:grid-cols-2 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <Logo />
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-zinc-400">
              Your first step into open source. Discover public GitHub repositories,
              understand beginner-friendly issues, and prepare reviewed pull requests
              with full human control.
            </p>
            <p className="mt-4 text-xs font-mono text-zinc-500">
              Built by team <span className="text-zinc-300">APEX_HAYES</span>
            </p>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
              Discover
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-sm text-zinc-400">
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
              <li>
                <a href="/#how-it-works" className="hover:text-zinc-100 transition-colors">
                  How It Works
                </a>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
              Workspace
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-sm text-zinc-400">
              <li>
                <Link to="/dashboard" className="hover:text-zinc-100 transition-colors">
                  Dashboard
                </Link>
              </li>
              <li>
                <Link to="/saved" className="hover:text-zinc-100 transition-colors">
                  Saved Repositories
                </Link>
              </li>
              <li>
                <Link to="/bookmarks" className="hover:text-zinc-100 transition-colors">
                  Bookmarked Issues
                </Link>
              </li>
              <li>
                <Link to="/pull-requests" className="hover:text-zinc-100 transition-colors">
                  Pull Requests
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-200">
              Account
            </h3>
            <ul className="mt-3.5 space-y-2.5 text-sm text-zinc-400">
              <li>
                <Link to="/signup" className="hover:text-zinc-100 transition-colors">
                  Create Account
                </Link>
              </li>
              <li>
                <Link to="/login" className="hover:text-zinc-100 transition-colors">
                  Sign In
                </Link>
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

        <div className="mt-12 pt-6 border-t border-white/[0.06] flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-zinc-500">
          <p>© {new Date().getFullYear()} FirstPR · APEX_HAYES. MIT Licensed.</p>
          <p>Read-only public GitHub API integration · Human approval required.</p>
        </div>
      </div>
    </footer>
  )
}
