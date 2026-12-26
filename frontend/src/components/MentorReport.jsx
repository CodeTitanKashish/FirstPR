import {
  BookOpen,
  AlertTriangle,
  GraduationCap,
  ListChecks,
  FolderGit2,
  Library,
  ExternalLink,
  Info,
  Sparkles,
  CheckCircle2,
  HelpCircle,
  Lightbulb,
} from 'lucide-react'

const CLASSIFICATION_STYLES = {
  verified: {
    label: 'Verified',
    className: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300',
    icon: CheckCircle2,
  },
  inferred: {
    label: 'Inferred',
    className: 'border-amber-500/30 bg-amber-500/10 text-amber-300',
    icon: HelpCircle,
  },
  suggested: {
    label: 'Suggested',
    className: 'border-sky-500/30 bg-sky-500/10 text-sky-300',
    icon: Lightbulb,
  },
}

const SOURCE_LABELS = {
  'github_api:issue': 'GitHub Issue',
  'github_api:metadata': 'GitHub Metadata',
  'github_api:languages': 'GitHub Languages',
  'github_api:readme': 'GitHub README',
  ai_reasoning: 'AI Reasoning',
}

function ClassificationBadge({ classification }) {
  const key = (classification || 'suggested').toLowerCase()
  const config = CLASSIFICATION_STYLES[key] || CLASSIFICATION_STYLES.suggested
  const Icon = config.icon
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${config.className}`}
    >
      <Icon className="h-3 w-3" />
      {config.label}
    </span>
  )
}

function SectionCard({ icon: Icon, title, children }) {
  return (
    <section className="rounded-xl border border-white/[0.08] bg-[#0f0f12] p-5">
      <div className="flex items-center gap-2.5 mb-3.5">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/[0.08] bg-zinc-900 text-emerald-400">
          <Icon className="h-3.5 w-3.5" />
        </span>
        <h3 className="text-sm font-semibold tracking-tight text-zinc-100">{title}</h3>
      </div>
      {children}
    </section>
  )
}

function TagList({ items, emptyText }) {
  if (!Array.isArray(items) || items.length === 0) {
    return <p className="text-xs text-zinc-500">{emptyText}</p>
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <span
          key={item}
          className="inline-flex items-center rounded-md border border-white/[0.09] bg-white/[0.03] px-2.5 py-1 text-xs text-zinc-300"
        >
          {item}
        </span>
      ))}
    </div>
  )
}

export default function MentorReport({ data }) {
  const source = data?.github_source
  const analysis = data?.mentor_analysis

  // Guard against malformed or incomplete payloads.
  if (
    !source ||
    !analysis ||
    !analysis.simple_explanation ||
    !analysis.problem_identification ||
    !analysis.prerequisites_and_skills ||
    !analysis.repository_context
  ) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-red-500/25 bg-red-500/[0.08] p-4 text-sm text-red-200"
      >
        The AI mentor returned incomplete or malformed data. Please try again.
      </div>
    )
  }

  const {
    simple_explanation,
    problem_identification,
    prerequisites_and_skills,
    investigation_steps = [],
    repository_context,
    learning_resources = [],
    uncertainty_note,
  } = analysis

  return (
    <div className="space-y-5">
      {/* Authoritative GitHub Source (distinct from AI interpretation) */}
      <div className="rounded-xl border border-white/[0.1] bg-zinc-900/50 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-white/[0.12] bg-zinc-950 px-2.5 py-0.5 text-[10px] font-mono uppercase tracking-wider text-zinc-300">
            From GitHub (Authoritative)
          </span>
          {source.state && (
            <span className="text-[11px] font-mono text-zinc-400 uppercase">
              {source.state}
            </span>
          )}
        </div>

        <p className="text-xs font-mono text-zinc-400">
          {source.repository} <span className="text-zinc-600">·</span>{' '}
          <span className="text-emerald-400">#{source.issue_number}</span>
        </p>
        <h2 className="mt-1 text-base font-semibold text-zinc-50 leading-snug">
          {source.title}
        </h2>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {Array.isArray(source.labels) && source.labels.length > 0 ? (
              source.labels.map((label) => (
                <span
                  key={label}
                  className={`rounded-full px-2 py-0.5 text-[11px] border ${
                    label.toLowerCase() === 'good first issue'
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                      : 'border-white/[0.08] bg-white/[0.03] text-zinc-400'
                  }`}
                >
                  {label}
                </span>
              ))
            ) : (
              <span className="text-[11px] text-zinc-500">No labels</span>
            )}
          </div>

          {source.html_url && (
            <a
              href={source.html_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-400 hover:text-emerald-300 transition-colors"
            >
              Open on GitHub
              <ExternalLink className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>

      {/* Divider labeling AI-generated interpretation */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-300">
          <Sparkles className="h-3.5 w-3.5" />
          AI Mentor Analysis (Guidance only — no code generated)
        </span>
        <div className="flex items-center gap-2 text-[11px] font-mono text-zinc-500">
          {data.model && <span>{data.model}</span>}
          {data.cached && (
            <span className="rounded border border-white/[0.08] bg-zinc-900 px-1.5 py-0.5 text-zinc-400">
              Cached
            </span>
          )}
        </div>
      </div>

      {/* 1. Simple Explanation */}
      <SectionCard icon={BookOpen} title="Simple Explanation">
        <p className="text-sm font-medium text-zinc-100 leading-relaxed">
          {simple_explanation.summary}
        </p>
        <p className="mt-2.5 text-sm text-zinc-400 leading-relaxed whitespace-pre-line">
          {simple_explanation.plain_language}
        </p>
      </SectionCard>

      {/* 2. Problem Identification */}
      <SectionCard icon={AlertTriangle} title="Problem Identification">
        <dl className="space-y-3.5 text-sm">
          <div>
            <dt className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              What problem exists
            </dt>
            <dd className="mt-1 text-zinc-300 leading-relaxed">
              {problem_identification.what_is_wrong}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              Why it matters
            </dt>
            <dd className="mt-1 text-zinc-400 leading-relaxed">
              {problem_identification.why_it_matters}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wider text-zinc-500">
              Expected outcome
            </dt>
            <dd className="mt-1 text-zinc-300 leading-relaxed">
              {problem_identification.expected_outcome}
            </dd>
          </div>
        </dl>
      </SectionCard>

      {/* 3. Required Skills / Prerequisites */}
      <SectionCard icon={GraduationCap} title="Required Skills & Prerequisites">
        <div className="space-y-4">
          <div>
            <p className="text-xs font-medium text-zinc-400 mb-2">Languages</p>
            <TagList
              items={prerequisites_and_skills.languages}
              emptyText="No specific languages identified."
            />
          </div>
          <div>
            <p className="text-xs font-medium text-zinc-400 mb-2">Frameworks & Tools</p>
            <TagList
              items={prerequisites_and_skills.frameworks_and_tools}
              emptyText="No specific frameworks or tools listed."
            />
          </div>
          <div>
            <p className="text-xs font-medium text-zinc-400 mb-2">Concepts to Learn First</p>
            <TagList
              items={prerequisites_and_skills.concepts_to_learn}
              emptyText="No additional concepts listed."
            />
          </div>
        </div>
      </SectionCard>

      {/* 4. Step-by-Step Investigation */}
      <SectionCard icon={ListChecks} title="Step-by-Step Investigation">
        {investigation_steps.length === 0 ? (
          <p className="text-xs text-zinc-500">No investigation steps provided.</p>
        ) : (
          <ol className="space-y-3">
            {investigation_steps.map((step) => (
              <li
                key={`${step.step_number}-${step.title}`}
                className="rounded-lg border border-white/[0.06] bg-zinc-900/40 p-3.5"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="text-sm font-medium text-zinc-100">
                    <span className="font-mono text-emerald-400 mr-2">
                      {step.step_number}.
                    </span>
                    {step.title}
                  </p>
                  <ClassificationBadge classification={step.classification} />
                </div>
                <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 leading-relaxed pl-5">
                  {step.description}
                </p>
              </li>
            ))}
          </ol>
        )}
      </SectionCard>

      {/* 5. Repository Context */}
      <SectionCard icon={FolderGit2} title="Repository Context">
        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`inline-flex items-center rounded-full border px-2 py-0.5 font-medium ${
              repository_context.context_available
                ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                : 'border-amber-500/25 bg-amber-500/10 text-amber-300'
            }`}
          >
            {repository_context.context_available
              ? 'Repository metadata inspected'
              : 'Repository metadata unavailable'}
          </span>
        </div>

        {Array.isArray(repository_context.claims) && repository_context.claims.length > 0 ? (
          <ul className="space-y-2.5">
            {repository_context.claims.map((item, idx) => (
              <li
                key={idx}
                className="rounded-lg border border-white/[0.06] bg-zinc-900/40 p-3 flex flex-col gap-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <ClassificationBadge classification={item.classification} />
                  <span className="text-[11px] font-mono text-zinc-500">
                    Source: {SOURCE_LABELS[item.source] || item.source}
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-zinc-300 leading-relaxed">
                  {item.claim}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-zinc-500">No repository context claims recorded.</p>
        )}

        <p className="mt-3 text-xs text-zinc-500 leading-relaxed">
          <span className="font-medium text-zinc-400">Limitations:</span>{' '}
          {repository_context.limitations}
        </p>
      </SectionCard>

      {/* 6. Learning Resources */}
      <SectionCard icon={Library} title="Learning Resources">
        {learning_resources.length === 0 ? (
          <p className="text-xs text-zinc-500">No learning resources suggested.</p>
        ) : (
          <ul className="space-y-2.5">
            {learning_resources.map((res, idx) => (
              <li
                key={`${res.title}-${idx}`}
                className="rounded-lg border border-white/[0.06] bg-zinc-900/40 p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium text-zinc-100">{res.title}</p>
                    {res.url && (
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                          res.is_official
                            ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                            : 'border-white/[0.1] bg-white/[0.03] text-zinc-400'
                        }`}
                      >
                        {res.is_official ? 'Official Docs' : 'External Link'}
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-zinc-400">{res.topic}</p>
                </div>

                {res.url && (
                  <a
                    href={res.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-white/10 bg-zinc-900 px-2.5 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 hover:text-white transition-colors"
                  >
                    Open Docs
                    <ExternalLink className="h-3 w-3" />
                  </a>
                )}
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      {/* Uncertainty Note */}
      {uncertainty_note && (
        <div className="rounded-xl border border-white/[0.08] bg-zinc-900/40 p-4 flex items-start gap-2.5 text-xs text-zinc-400 leading-relaxed">
          <Info className="h-4 w-4 shrink-0 mt-0.5 text-zinc-500" />
          <div>
            <p className="font-medium text-zinc-300 mb-0.5">Note on Uncertainty</p>
            <p>{uncertainty_note}</p>
          </div>
        </div>
      )}
    </div>
  )
}
