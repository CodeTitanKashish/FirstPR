import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import {
  ArrowRight,
  Search,
  CircleDot,
  Sparkles,
  GitPullRequest,
  ShieldCheck,
  BookOpen,
  Code2,
  CheckCircle2,
  Lock,
  Layers,
  Eye,
  Compass,
} from 'lucide-react'
import Navbar from '../components/Navbar'
import Footer from '../components/Footer'
import Button from '../components/Button'
import FeatureCard from '../components/FeatureCard'
import { parseRepoInput } from '../services/api'

const POPULAR_REPOS = [
  { slug: 'fastapi/fastapi', tag: 'Python · Web' },
  { slug: 'facebook/react', tag: 'JavaScript · UI' },
  { slug: 'microsoft/vscode', tag: 'TypeScript · Editor' },
  { slug: 'tiangolo/typer', tag: 'Python · CLI' },
]

const CAPABILITIES = [
  {
    icon: Search,
    title: 'Repository Explorer',
    description:
      'Inspect any public GitHub repository — stars, forks, languages, default branch, and README — without a personal token.',
    badge: 'Available',
  },
  {
    icon: CircleDot,
    title: 'Beginner Issue Discovery',
    description:
      'Filter real open issues (pull requests excluded automatically) by custom label or good first issue.',
    badge: 'Available',
  },
  {
    icon: Layers,
    title: 'Personal Workspace',
    description:
      'Save repositories and bookmark issues in your account so you can build a focused shortlist over time.',
    badge: 'Available',
  },
  {
    icon: Sparkles,
    title: 'AI Issue Mentor',
    description:
      'Structured plain-language explanations with Verified, Inferred, and Suggested labels when enabled by the deployment.',
    badge: 'Available',
  },
  {
    icon: Code2,
    title: 'Code Suggestions & Human Approval',
    description:
      'Review unified diffs pinned to exact Git commit SHAs and explicitly approve or reject every proposed change.',
    badge: 'Available',
  },
  {
    icon: GitPullRequest,
    title: 'PR Preparation & Validation',
    description:
      'Run safe syntax/integrity checks and generate SHA-256-verified PR drafts — zero automatic commits or pushes.',
    badge: 'Available',
  },
]

const STEPS = [
  {
    step: '01',
    icon: Compass,
    title: 'Explore a repository',
    description:
      'Search any public GitHub owner/repo slug to review its stack, activity, and README in one clean view.',
  },
  {
    step: '02',
    icon: CircleDot,
    title: 'Pick an approachable issue',
    description:
      'Filter for good first issue labels and bookmark promising tasks directly into your workspace.',
  },
  {
    step: '03',
    icon: ShieldCheck,
    title: 'Review & validate changes',
    description:
      'Inspect diffs, verify syntax checks, and keep explicit human sign-off on every line proposed.',
  },
  {
    step: '04',
    icon: GitPullRequest,
    title: 'Prepare your first PR',
    description:
      'Copy a clean branch name, PR title, and structured description to submit on GitHub yourself.',
  },
]

const BENEFITS = [
  {
    icon: Eye,
    title: 'Real GitHub Data Only',
    description:
      'Every repository view and issue list comes straight from the live public GitHub REST API — never fabricated.',
  },
  {
    icon: ShieldCheck,
    title: 'Human Always in Control',
    description:
      'FirstPR never creates branches, commits, pushes, or pull requests behind your back.',
  },
  {
    icon: Lock,
    title: 'Secure by Default',
    description:
      'Argon2id passwords, HttpOnly session cookies, SHA-256 snapshot verification, and no stored GitHub tokens.',
  },
  {
    icon: BookOpen,
    title: 'Built for First-Timers',
    description:
      'Clear workflows replace intimidating jargon so students and new contributors can move step by step.',
  },
]

export default function LandingPage() {
  const [searchInput, setSearchInput] = useState('')
  const [searchMode, setSearchMode] = useState('issues') // 'issues' | 'explore'
  const navigate = useNavigate()

  const handleDiscoverySearch = (event) => {
    event.preventDefault()
    const raw = searchInput.trim()
    if (!raw) {
      navigate(searchMode === 'issues' ? '/issues' : '/explore')
      return
    }
    const parsed = parseRepoInput(raw)
    const slug = parsed ? `${parsed.owner}/${parsed.repo}` : raw
    if (searchMode === 'issues') {
      navigate(`/issues?repo=${encodeURIComponent(slug)}&beginner_friendly=true`)
    } else {
      navigate(`/explore?repo=${encodeURIComponent(slug)}`)
    }
  }

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <Navbar />

      <main className="flex-1 overflow-x-hidden">
        {/* Coursera-inspired Split Discovery Hero */}
        <section className="relative overflow-hidden border-b border-white/[0.07]">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-dot-grid opacity-20 [mask-image:radial-gradient(ellipse_at_top,black_25%,transparent_75%)]"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-48 right-1/4 h-[420px] w-[720px] rounded-full bg-emerald-500/[0.09] blur-[140px]"
          />

          <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-22 lg:py-24">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-10 items-center">
              {/* Left: Messaging + Live Search */}
              <div className="lg:col-span-7">
                <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/25 bg-emerald-500/[0.08] px-3.5 py-1 text-xs font-medium text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  <span>Open-Source Contribution Assistant · By APEX_HAYES</span>
                </div>

                <h1 className="mt-6 text-4xl sm:text-5xl lg:text-[3.5rem] font-semibold tracking-tight leading-[1.08] text-zinc-50">
                  Go from curious learner to{' '}
                  <span className="bg-gradient-to-r from-emerald-300 via-emerald-400 to-teal-300 bg-clip-text text-transparent">
                    first merged PR
                  </span>
                  .
                </h1>

                <p className="mt-5 max-w-xl text-base sm:text-lg leading-relaxed text-zinc-300/90">
                  Search any public GitHub repository, surface beginner-friendly issues,
                  and follow a guided, human-approved contribution workflow built for
                  your first pull request.
                </p>

                {/* Interactive Discovery Search Panel */}
                <form
                  onSubmit={handleDiscoverySearch}
                  className="mt-8 rounded-2xl border border-white/[0.1] bg-[#0f0f12] p-2.5 shadow-2xl max-w-xl"
                >
                  <div className="flex items-center gap-1 mb-2 px-1">
                    <button
                      type="button"
                      onClick={() => setSearchMode('issues')}
                      className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors cursor-pointer ${
                        searchMode === 'issues'
                          ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/25'
                          : 'text-zinc-400 hover:text-zinc-200 border border-transparent'
                      }`}
                    >
                      Find Beginner Issues
                    </button>
                    <button
                      type="button"
                      onClick={() => setSearchMode('explore')}
                      className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors cursor-pointer ${
                        searchMode === 'explore'
                          ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/25'
                          : 'text-zinc-400 hover:text-zinc-200 border border-transparent'
                      }`}
                    >
                      Explore Repository
                    </button>
                  </div>
                  <div className="flex flex-col sm:flex-row gap-2">
                    <div className="relative flex-1">
                      <Search className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-500" />
                      <input
                        type="text"
                        value={searchInput}
                        onChange={(e) => setSearchInput(e.target.value)}
                        placeholder="e.g. fastapi/fastapi or GitHub URL"
                        aria-label="Repository owner and name"
                        className="h-11 w-full rounded-xl border border-white/[0.08] bg-[#09090b] pl-10 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                      />
                    </div>
                    <Button type="submit" variant="primary" size="md" className="h-11 px-5 shrink-0">
                      Search
                      <ArrowRight className="h-4 w-4" />
                    </Button>
                  </div>
                </form>

                {/* Quick-pick public repositories */}
                <div className="mt-5 flex flex-wrap items-center gap-2">
                  <span className="text-xs text-zinc-500">Try a public repo:</span>
                  {POPULAR_REPOS.map((repo) => (
                    <Link
                      key={repo.slug}
                      to={`/issues?repo=${encodeURIComponent(repo.slug)}&beginner_friendly=true`}
                      className="inline-flex items-center gap-1.5 rounded-full border border-white/[0.09] bg-zinc-900/70 px-3 py-1 text-xs font-mono text-zinc-300 hover:border-emerald-500/35 hover:text-emerald-300 transition-colors"
                    >
                      {repo.slug}
                    </Link>
                  ))}
                </div>
              </div>

              {/* Right: Guided Contribution Path Preview Card */}
              <div className="lg:col-span-5">
                <div className="rounded-2xl border border-white/[0.1] bg-[#0f0f12] p-6 sm:p-7 shadow-2xl">
                  <div className="flex items-center justify-between pb-4 border-b border-white/[0.07]">
                    <div>
                      <p className="text-[11px] font-mono uppercase tracking-wider text-emerald-400">
                        Guided Path
                      </p>
                      <h2 className="mt-0.5 text-lg font-semibold text-zinc-50">
                        Your First Contribution
                      </h2>
                    </div>
                    <span className="rounded-full border border-white/[0.1] bg-zinc-900 px-2.5 py-1 text-[11px] font-mono text-zinc-300">
                      4 Steps
                    </span>
                  </div>

                  <ol className="mt-5 space-y-4">
                    {STEPS.map((item) => {
                      const Icon = item.icon
                      return (
                        <li key={item.step} className="flex items-start gap-3.5">
                          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-emerald-500/20 bg-emerald-500/[0.08] text-emerald-400">
                            <Icon className="h-4 w-4" />
                          </span>
                          <div className="min-w-0 pt-0.5">
                            <p className="text-sm font-semibold text-zinc-100">
                              <span className="font-mono text-xs text-zinc-500 mr-1.5">
                                {item.step}.
                              </span>
                              {item.title}
                            </p>
                            <p className="mt-0.5 text-xs leading-relaxed text-zinc-400">
                              {item.description}
                            </p>
                          </div>
                        </li>
                      )
                    })}
                  </ol>

                  <div className="mt-6 pt-5 border-t border-white/[0.07] flex flex-wrap items-center justify-between gap-3">
                    <span className="inline-flex items-center gap-1.5 text-xs text-zinc-400">
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                      No GitHub token needed to browse
                    </span>
                    <Link
                      to="/signup"
                      className="text-xs font-semibold text-emerald-400 hover:text-emerald-300 transition-colors"
                    >
                      Create free account →
                    </Link>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Explore Capabilities Catalog */}
        <section id="features" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="max-w-2xl">
              <p className="text-xs font-mono uppercase tracking-widest text-emerald-400">
                Platform Modules
              </p>
              <h2 className="mt-2.5 text-3xl sm:text-4xl font-semibold tracking-tight text-zinc-50">
                Structured tools for every stage of open source
              </h2>
              <p className="mt-3 text-base leading-relaxed text-zinc-400">
                Explore repositories and issues as a guest, then sign in to save your
                shortlist, review suggestions, and prepare pull request packages.
              </p>
            </div>
            <Button variant="outline" size="sm" to="/dashboard" className="shrink-0 self-start md:self-auto">
              Open Workspace
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>

          <div className="mt-12 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {CAPABILITIES.map((feature) => (
              <FeatureCard key={feature.title} {...feature} />
            ))}
          </div>
        </section>

        {/* How It Works */}
        <section
          id="how-it-works"
          className="border-t border-white/[0.07] bg-[#0b0b0e]"
        >
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
            <div className="max-w-2xl">
              <p className="text-xs font-mono uppercase tracking-widest text-emerald-400">
                How It Works
              </p>
              <h2 className="mt-2.5 text-3xl sm:text-4xl font-semibold tracking-tight text-zinc-50">
                A clear path from discovery to submission
              </h2>
            </div>

            <div className="mt-12 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {STEPS.map((item) => {
                const Icon = item.icon
                return (
                  <div
                    key={item.step}
                    className="flex flex-col rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 transition-colors hover:border-emerald-500/30"
                  >
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-0.5 font-mono text-xs font-medium text-emerald-300">
                        Step {item.step}
                      </span>
                      <Icon className="h-4 w-4 text-zinc-500" />
                    </div>
                    <h3 className="mt-5 text-base font-semibold tracking-tight text-zinc-100">
                      {item.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                      {item.description}
                    </p>
                  </div>
                )
              })}
            </div>
          </div>
        </section>

        {/* Benefits */}
        <section id="benefits" className="border-t border-white/[0.07]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
            <div className="max-w-2xl">
              <p className="text-xs font-mono uppercase tracking-widest text-emerald-400">
                Why FirstPR
              </p>
              <h2 className="mt-2.5 text-3xl sm:text-4xl font-semibold tracking-tight text-zinc-50">
                Designed for trust, clarity, and learning
              </h2>
            </div>

            <div className="mt-12 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {BENEFITS.map((benefit) => {
                const Icon = benefit.icon
                return (
                  <div
                    key={benefit.title}
                    className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6"
                  >
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/[0.1] bg-zinc-900 text-emerald-400">
                      <Icon className="h-4.5 w-4.5" />
                    </span>
                    <h3 className="mt-4 text-base font-semibold text-zinc-100">
                      {benefit.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                      {benefit.description}
                    </p>
                  </div>
                )
              })}
            </div>
          </div>
        </section>

        {/* Bottom CTA */}
        <section className="border-t border-white/[0.07] bg-[#0b0b0e]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-16 sm:py-20">
            <div className="rounded-2xl border border-emerald-500/20 bg-gradient-to-br from-emerald-500/[0.08] via-[#0f0f12] to-[#0f0f12] px-6 py-12 sm:px-12 sm:py-14 flex flex-col lg:flex-row lg:items-center justify-between gap-8">
              <div className="max-w-xl">
                <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-zinc-50">
                  Start your first open-source contribution today
                </h2>
                <p className="mt-3 text-base leading-relaxed text-zinc-300/85">
                  Browse real GitHub repositories right away, or create a free account
                  to save repositories, bookmark issues, and prepare pull requests.
                </p>
              </div>
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 shrink-0">
                <Button variant="primary" size="lg" to="/signup" className="px-6">
                  Create Free Account
                  <ArrowRight className="h-4 w-4" />
                </Button>
                <Button variant="secondary" size="lg" to="/login" className="px-6">
                  Sign In
                </Button>
              </div>
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  )
}
