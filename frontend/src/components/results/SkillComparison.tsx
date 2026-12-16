import { useMemo, useState } from 'react'
import { Check, Search, X } from 'lucide-react'
import { Badge, Card, CardContent, CardHeader } from '../ui'
import { buildSkillComparisonRows, countSkillFilter, filterSkills, type SkillFilter } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'
import { SkillStatusBadge } from './SkillStatusBadge'

const filters: { value: SkillFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'matched', label: 'Matched' },
  { value: 'required-gaps', label: 'Required gaps' },
  { value: 'preferred-gaps', label: 'Preferred gaps' },
]

export function SkillComparison({ result }: { result: MatchAnalysisResponse }) {
  const [activeFilter, setActiveFilter] = useState<SkillFilter>('all')
  const [query, setQuery] = useState('')
  const rows = useMemo(() => buildSkillComparisonRows(result), [result])
  const visibleRows = useMemo(() => filterSkills(rows, activeFilter, query), [rows, activeFilter, query])

  return (
    <Card>
      <CardHeader className="gap-4">
        <div>
          <h2 className="text-base font-semibold tracking-tight text-heading">Skill comparison</h2>
          <p className="mt-1 text-sm text-secondary">Skills classified as required or preferred in the job description.</p>
        </div>
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div role="group" aria-label="Filter skills" className="flex flex-wrap gap-2">
            {filters.map(({ value, label }) => {
              const active = activeFilter === value
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setActiveFilter(value)}
                  className={`inline-flex min-h-9 items-center gap-1.5 rounded-control border px-3 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${active ? 'border-heading bg-heading text-white' : 'border-border bg-white text-secondary hover:bg-subtle'}`}
                >
                  {label}<span className={active ? 'text-white/75 tabular-nums' : 'text-muted tabular-nums'}>{countSkillFilter(rows, value)}</span>
                </button>
              )
            })}
          </div>
          <div className="relative w-full lg:max-w-xs">
            <label htmlFor="skill-search" className="sr-only">Search skills</label>
            <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
            <input
              id="skill-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.currentTarget.value)}
              placeholder="Search skills"
              className="min-h-10 w-full rounded-control border border-border bg-white py-2 pl-9 pr-9 text-sm text-heading placeholder:text-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-900/10"
            />
            {query && (
              <button type="button" onClick={() => setQuery('')} aria-label="Clear skill search" className="absolute right-2 top-1/2 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-1">
                <X aria-hidden="true" className="size-4" />
              </button>
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent>
        {visibleRows.length > 0 ? (
          <>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full border-collapse text-left text-sm">
                <caption className="sr-only">Comparison of job requirements with skills detected in the resume</caption>
                <thead>
                  <tr className="border-b border-border text-xs font-medium uppercase tracking-wide text-muted">
                    <th scope="col" className="pb-3 pr-4">Skill</th>
                    <th scope="col" className="pb-3 pr-4">Requirement</th>
                    <th scope="col" className="pb-3">Resume status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {visibleRows.map((row) => <tr key={`${row.requirement}-${row.skill}`}>
                    <th scope="row" className="max-w-[28rem] break-words py-3 pr-4 font-medium text-heading">{row.skill}</th>
                    <td className="py-3 pr-4"><RequirementBadge requirement={row.requirement} /></td>
                    <td className="py-3"><SkillStatusBadge status={row.status} /></td>
                  </tr>)}
                </tbody>
              </table>
            </div>
            <ul className="grid gap-2 md:hidden" aria-label="Skill comparison results">
              {visibleRows.map((row) => (
                <li key={`${row.requirement}-${row.skill}`} className="flex min-w-0 items-center justify-between gap-3 rounded-control border border-border px-3 py-3">
                  <div className="min-w-0">
                    <p className="break-words text-sm font-medium text-heading">{row.skill}</p>
                    <div className="mt-1.5"><RequirementBadge requirement={row.requirement} /></div>
                  </div>
                  <SkillStatusBadge status={row.status} />
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="rounded-control bg-subtle/70 px-4 py-5 text-sm text-secondary" role="status">
            {rows.length === 0
              ? 'No required or preferred skills are available to compare.'
              : 'No skills match this filter and search. Try another filter or clear your search.'}
          </p>
        )}
        <p className="mt-4 flex items-start gap-2 text-xs leading-5 text-secondary">
          <Check aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-muted" />
          A skill may be missing from the extracted resume text even when you have experience with it.
        </p>
      </CardContent>
    </Card>
  )
}

function RequirementBadge({ requirement }: { requirement: 'required' | 'preferred' }) {
  return <Badge variant={requirement === 'required' ? 'default' : 'neutral'}>{requirement === 'required' ? 'Required' : 'Preferred'}</Badge>
}
