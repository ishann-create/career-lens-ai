import { useMemo, useState } from 'react'
import { RotateCcw, Search, X } from 'lucide-react'
import { Badge, Card, CardContent, CardHeader, ProgressBar } from '../ui'
import { useAnalysis } from '../../context/useAnalysis'
import { getCategoryCoverage, getSkillGaps, type GapRequirement, type SkillGapEntry } from '../../lib/skillGapUtils'
import type { MatchAnalysisResponse } from '../../types/match'
import { SkillGapCategoryCoverage } from './SkillGapCategoryCoverage'
import { SkillGapItemCard } from './SkillGapItemCard'

type GapFilter = 'all' | GapRequirement | 'unreviewed' | 'reviewed'

const filterOptions: { value: GapFilter; label: string }[] = [
  { value: 'all', label: 'All gaps' },
  { value: 'required', label: 'Required' },
  { value: 'preferred', label: 'Preferred' },
  { value: 'unclear', label: 'Unclassified' },
  { value: 'unreviewed', label: 'Unreviewed' },
  { value: 'reviewed', label: 'Reviewed' },
]

function matchesFilter(gap: SkillGapEntry, filter: GapFilter, reviewed: Set<string>): boolean {
  if (filter === 'all') return true
  if (filter === 'reviewed') return reviewed.has(gap.id)
  if (filter === 'unreviewed') return !reviewed.has(gap.id)
  return gap.requirement === filter
}

function GapCounts({ gaps }: { gaps: SkillGapEntry[] }) {
  const required = gaps.filter((gap) => gap.requirement === 'required').length
  const preferred = gaps.filter((gap) => gap.requirement === 'preferred').length
  const unclear = gaps.filter((gap) => gap.requirement === 'unclear').length
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Count label="Required gaps" value={required} />
      <Count label="Preferred gaps" value={preferred} />
      <Count label="Unclassified" value={unclear} />
      <Count label="Total detected gaps" value={gaps.length} emphasized />
    </dl>
  )
}

function Count({ label, value, emphasized = false }: { label: string; value: number; emphasized?: boolean }) {
  return (
    <div className="rounded-control border border-border px-3 py-3">
      <dt className="text-xs leading-5 text-secondary">{label}</dt>
      <dd className={`mt-1 text-xl font-semibold tabular-nums ${emphasized ? 'text-accent' : 'text-heading'}`}>{value}</dd>
    </div>
  )
}

export function SkillGapAnalysis({ result }: { result: MatchAnalysisResponse }) {
  const { available, gaps } = useMemo(() => getSkillGaps(result), [result])
  const { reviewedGapIds, setGapReviewed, resetReviewedGaps } = useAnalysis()
  const [activeFilter, setActiveFilter] = useState<GapFilter>('all')
  const [query, setQuery] = useState('')
  const reviewed = useMemo(() => new Set(reviewedGapIds), [reviewedGapIds])
  const reviewedCount = gaps.filter((gap) => reviewed.has(gap.id)).length
  const normalizedQuery = query.trim().toLocaleLowerCase()
  const visibleGaps = gaps.filter((gap) => matchesFilter(gap, activeFilter, reviewed)
    && (!normalizedQuery || `${gap.skill} ${gap.category ?? ''}`.toLocaleLowerCase().includes(normalizedQuery)))
  const requiredCount = gaps.filter((gap) => gap.requirement === 'required').length
  const preferredCount = gaps.filter((gap) => gap.requirement === 'preferred').length
  const hasCategoryData = getCategoryCoverage(result) !== null

  if (!available) {
    return (
      <div className="grid gap-4">
        <Card>
          <CardHeader>
            <h2 className="text-base font-semibold text-heading">Skill gap analysis</h2>
          </CardHeader>
          <CardContent><p className="text-sm leading-6 text-secondary">Classified missing-skill data was not available in this analysis, so gap counts and review controls cannot be shown.</p></CardContent>
        </Card>
        {hasCategoryData && <SkillGapCategoryCoverage result={result} />}
      </div>
    )
  }

  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader className="gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold tracking-tight text-heading">Prioritized skill gaps</h2>
              <p className="mt-1 max-w-3xl text-sm leading-6 text-secondary">Review skills requested by this role that were not detected in your resume. Priority reflects the job’s requirement classification; it does not measure your proficiency or employability.</p>
            </div>
            <Badge variant="neutral">Backend-prioritized</Badge>
          </div>
          <GapCounts gaps={gaps} />
        </CardHeader>
        <CardContent>
          {gaps.length === 0 ? (
            <div className="rounded-control border border-emerald-900/10 bg-success-background px-4 py-4">
              <p className="text-sm font-medium text-heading">All classified job skills were detected in your resume.</p>
              <p className="mt-1 text-xs leading-5 text-secondary">Resume extraction can miss relevant experience. This result does not guarantee job readiness or an employment outcome.</p>
            </div>
          ) : (
            <div className="grid gap-5">
              <div className="grid gap-3 rounded-control bg-subtle/60 p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                <div>
                  <p className="text-sm font-medium text-heading">Review checklist</p>
                  <p className="mt-1 text-xs text-secondary">Reviewed means you have looked at the requirement. It does not indicate mastery.</p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-sm tabular-nums text-secondary">{reviewedCount} of {gaps.length} reviewed</span>
                  <button type="button" disabled={reviewedCount === 0} onClick={resetReviewedGaps} className="inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-secondary hover:bg-white hover:text-heading disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                    <RotateCcw aria-hidden="true" className="size-4" />Reset checklist
                  </button>
                </div>
                <ProgressBar value={(reviewedCount / gaps.length) * 100} label="Review progress" color="success" showPercentage className="sm:col-span-2" />
                {reviewedCount === gaps.length && <p role="status" className="text-sm font-medium text-success sm:col-span-2">All identified gaps reviewed.</p>}
              </div>

              <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(220px,280px)] lg:items-center">
                <div role="group" aria-label="Filter skill gaps" className="flex flex-wrap gap-2">
                  {filterOptions.map(({ value, label }) => {
                    const count = gaps.filter((gap) => matchesFilter(gap, value, reviewed)).length
                    const active = activeFilter === value
                    return <button key={value} type="button" aria-pressed={active} onClick={() => setActiveFilter(value)} className={`inline-flex min-h-10 items-center gap-2 rounded-control border px-3 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${active ? 'border-heading bg-heading text-white' : 'border-border bg-white text-secondary hover:bg-subtle'}`}>
                      {label}<span className={active ? 'text-white/75 tabular-nums' : 'text-muted tabular-nums'}>{count}</span>
                    </button>
                  })}
                </div>
                <div className="relative">
                  <label htmlFor="gap-search" className="sr-only">Search skill gaps</label>
                  <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
                  <input id="gap-search" type="search" value={query} onChange={(event) => setQuery(event.currentTarget.value)} placeholder="Search gaps" className="min-h-10 w-full rounded-control border border-border bg-white py-2 pl-9 pr-9 text-sm text-heading placeholder:text-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-900/10" />
                  {query && <button type="button" onClick={() => setQuery('')} aria-label="Clear skill gap search" className="absolute right-2 top-1/2 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-1"><X aria-hidden="true" className="size-4" /></button>}
                </div>
              </div>

              {visibleGaps.length > 0 ? (
                <ol className="grid gap-3" aria-label="Prioritized skill gap checklist">
                  {visibleGaps.map((gap) => <SkillGapItemCard key={gap.id} gap={gap} reviewed={reviewed.has(gap.id)} onReviewedChange={(value) => setGapReviewed(gap.id, value)} />)}
                </ol>
              ) : (
                <p role="status" className="rounded-control bg-subtle/70 px-4 py-5 text-sm text-secondary">No skill gaps match this filter and search. Try another filter or clear your search.</p>
              )}
            </div>
          )}
          <p className="mt-5 border-t border-border pt-4 text-xs leading-5 text-secondary">A skill missing from extracted resume text may still be something you know. Only add experience to your resume when it is accurate.</p>
          {requiredCount + preferredCount === 0 && gaps.length > 0 && <p className="mt-2 text-xs leading-5 text-secondary">The current gaps are unclassified in the job description; they are shown separately from required and preferred priorities.</p>}
        </CardContent>
      </Card>
      <SkillGapCategoryCoverage result={result} />
    </div>
  )
}
