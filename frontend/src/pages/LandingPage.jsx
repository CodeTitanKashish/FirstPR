import {
  ArrowRight,
  Search,
  CircleDot,
  Sparkles,
  GitPullRequest,
  ShieldCheck,
  Terminal,
  BookOpen,
  Code2,
} from 'lucide-react'
import Navbar from '../components/Navbar'
import Footer from '../components/Footer'
import Button from '../components/Button'
import FeatureCard from '../components/FeatureCard'

const FEATURES = [
  {
    icon: Search,
    title: 'Repository Exploration',
    description:
      'Inspect any public GitHub repository—stars, forks, languages, default branch, and README—without needing a personal access token.',
    badge: 'Available',
  },
  {
    icon: CircleDot,
    title: 'Beginner-Friendly Issue Discovery',
    description:
      'Filter real open issues (automatically excluding pull requests) by label or jump straight to issues tagged good first issue.',
    badge: 'Available',
  },
  {
    icon: Sparkles,
    title: 'AI Issue Explanations',
    description:
      'Plain-language breakdowns of complex issue threads, acceptance criteria, and relevant files so newcomers understand what is being asked.',
    badge: 'Planned',
  },
  {
    icon: ShieldCheck,
    title: 'AI Code Suggestions with Human Approval',
    description:
      'Review proposed edits side by side before applying anything—you stay in full control of every line you write and commit.',
    badge: 'Planned',
  },
  {
    icon: GitPullRequest,
    title: 'First Pull Request Workflow',
    description:
      'Clear step-by-step guidance from forking and branching to writing clean commit messages and opening a thoughtful pull request.',
    badge: 'Planned',
  },
]

const STEPS = [
  {
    step: '01',
    icon: BookOpen,
    title: 'Pick a repository',
    description:
      'Enter any public GitHub owner/repo slug to review its tech stack, activity, and README in one focused view.',
  },
  {
    step: '02',
    icon: CircleDot,
    title: 'Find a beginner issue',
    description:
      'Toggle the good first issue filter or search by label to surface open issues that match your skills.',
  },
  {
    step: '03',
    icon: Code2,
    title: 'Understand & contribute',
    description:
      'Read the issue context on GitHub, prepare your local fix with confidence, and review every change yourself.',
  },
  {
    step: '04',
    icon: GitPullRequest,
    title: 'Open your first PR',
    description:
      'Follow a clean branch and pull-request workflow to submit your contribution to the open-source community.',
  },
]

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <Navbar />

      <main className="flex-1 overflow-x-hidden">
        {/* Hero */}
        <section className="relative overflow-hidden border-b border-white/[0.06]">
          {/* Subtle top emerald glow + dot grid */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-dot-grid opacity-25 [mask-image:radial-gradient(ellipse_at_center,black_20%,transparent_75%)]"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute -top-44 left-1/2 -translate-x-1/2 h-[420px] w-[760px] rounded-full bg-emerald-500/[0.08] blur-[130px]"
          />

          <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 pt-20 pb-20 sm:pt-28 sm:pb-28 text-center">
            <div className="inline-flex items-center gap-2 rounded-full border border-white/[0.1] bg-zinc-900/80 px-3.5 py-1.5 text-xs font-medium text-zinc-300 backdrop-blur">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              <span>Public GitHub Explorer &amp; Issue Discovery</span>
            </div>

            <h1 className="mx-auto mt-7 max-w-4xl text-4xl sm:text-5xl lg:text-[4rem] font-semibold tracking-tight leading-[1.08] text-zinc-50">
              Your first step into{' '}
              <span className="bg-gradient-to-r from-emerald-300 via-emerald-400 to-teal-300 bg-clip-text text-transparent">
                open source
              </span>
              .
            </h1>

            <p className="mx-auto mt-6 max-w-2xl text-base sm:text-lg lg:text-[19px] leading-relaxed text-zinc-300/90">
              FirstPR helps beginners explore public GitHub repositories, discover
              approachable open issues, and follow a clear path to their first pull
              request—without guesswork.
            </p>

            <div className="mt-10 flex flex-col sm:flex-row items-center justify-center gap-3.5">
              <Button variant="primary" size="lg" to="/explore" className="w-full sm:w-auto px-6">
                Explore Repositories
                <ArrowRight className="h-4 w-4" />
              </Button>
              <Button
                variant="secondary"
                size="lg"
                href="#how-it-works"
                className="w-full sm:w-auto px-6"
              >
                How It Works
              </Button>
            </div>

            {/* Subtle illustrative API workflow preview */}
            <div className="mx-auto mt-16 max-w-4xl rounded-2xl border border-white/[0.09] bg-[#0c0c0f]/95 shadow-2xl overflow-hidden text-left">
              <div className="flex items-center justify-between border-b border-white/[0.07] bg-zinc-900/50 px-5 py-3">
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-700" />
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-700" />
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-700" />
                </div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-mono text-zinc-500">
                  <Terminal className="h-3 w-3" />
                  workflow example
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-white/[0.06] font-mono text-xs sm:text-[13px] leading-relaxed">
                <div className="p-5 sm:p-6 overflow-x-auto">
                  <p className="text-zinc-500"># 1. Inspect any public repository</p>
                  <p className="text-zinc-200 mt-1.5 whitespace-nowrap">
                    <span className="text-emerald-400">GET</span>{' '}
                    /api/repositories/<span className="text-zinc-400">{'{owner}'}</span>/
                    <span className="text-zinc-400">{'{repo}'}</span>
                  </p>
                  <p className="text-zinc-500 mt-3 text-[11px]">
                    Metadata · Languages · Stars · README
                  </p>
                </div>
                <div className="p-5 sm:p-6 overflow-x-auto">
                  <p className="text-zinc-500"># 2. Filter beginner-friendly issues</p>
                  <p className="text-zinc-200 mt-1.5 whitespace-nowrap">
                    <span className="text-emerald-400">GET</span>{' '}
                    /api/repositories/<span className="text-zinc-400">{'{owner}'}</span>/
                    <span className="text-zinc-400">{'{repo}'}</span>/issues?
                    <span className="text-teal-300">beginner_friendly=true</span>
                  </p>
                  <p className="text-zinc-500 mt-3 text-[11px]">
                    Read-only public API · No token required
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Features */}
        <section id="features" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-24 sm:py-28">
          <div className="max-w-2xl">
            <p className="text-xs font-mono uppercase tracking-widest text-emerald-400">
              Platform Capabilities
            </p>
            <h2 className="mt-3 text-3xl sm:text-4xl font-semibold tracking-tight text-zinc-50">
              Everything you need to make a confident first contribution
            </h2>
            <p className="mt-4 text-base leading-relaxed text-zinc-400">
              Live GitHub repository exploration and issue discovery are ready today.
              AI-assisted explanations and guided PR workflows are clearly marked on
              our roadmap.
            </p>
          </div>

          {/* Balanced 3-over-2 grid on desktop */}
          <div className="mt-14 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-5">
            {FEATURES.map((feature, index) => (
              <FeatureCard
                key={feature.title}
                {...feature}
                className={
                  index < 3
                    ? 'lg:col-span-2'
                    : index === 3
                    ? 'lg:col-span-3'
                    : 'md:col-span-2 lg:col-span-3'
                }
              />
            ))}
          </div>
        </section>

        {/* How it works */}
        <section
          id="how-it-works"
          className="border-t border-white/[0.06] bg-[#0b0b0e]"
        >
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-24 sm:py-28">
            <div className="max-w-2xl">
              <p className="text-xs font-mono uppercase tracking-widest text-emerald-400">
                How It Works
              </p>
              <h2 className="mt-3 text-3xl sm:text-4xl font-semibold tracking-tight text-zinc-50">
                From curious developer to merged pull request
              </h2>
            </div>

            <div className="mt-14 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {STEPS.map((item) => {
                const Icon = item.icon
                return (
                  <div
                    key={item.step}
                    className="flex flex-col rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 transition-colors hover:border-white/[0.15]"
                  >
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center rounded-md border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 font-mono text-xs font-medium text-emerald-300">
                        {item.step}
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

        {/* Bottom CTA */}
        <section className="border-t border-white/[0.06]">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 py-20 sm:py-24">
            <div className="rounded-2xl border border-white/[0.09] bg-[#0f0f12] px-6 py-14 sm:px-12 sm:py-16 text-center">
              <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-zinc-50">
                Ready to find your first open-source issue?
              </h2>
              <p className="mx-auto mt-3.5 max-w-xl text-base leading-relaxed text-zinc-400">
                Open the workspace dashboard or jump straight into exploring public
                GitHub repositories—no account setup needed.
              </p>
              <div className="mt-8 flex flex-col sm:flex-row items-center justify-center gap-3.5">
                <Button variant="primary" size="lg" to="/explore" className="w-full sm:w-auto px-6">
                  Explore Repositories
                  <ArrowRight className="h-4 w-4" />
                </Button>
                <Button variant="outline" size="lg" to="/dashboard" className="w-full sm:w-auto px-6">
                  Open Dashboard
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
