import { CheckCheck, CircleAlert, ListChecks } from 'lucide-react'
import { Card } from '../ui'
import { getSkillSummaryCounts } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'

export function SkillSummary({ result }: { result: MatchAnalysisResponse }) {
  const counts = getSkillSummaryCounts(result)
  const metrics = [
    { label: 'Matched skills', count: counts.matched, icon: CheckCheck, tone: 'text-success bg-success-background' },
    { label: 'Required skills not detected', count: counts.missingRequired, icon: CircleAlert, tone: 'text-warning bg-warning-background' },
    { label: 'Preferred skills not detected', count: counts.missingPreferred, icon: ListChecks, tone: 'text-secondary bg-subtle' },
  ]

  return (
    <section aria-labelledby="skill-summary-heading" className="grid gap-3">
      <h2 id="skill-summary-heading" className="text-sm font-semibold text-heading">Skill summary</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        {metrics.map(({ label, count, icon: Icon, tone }) => (
          <Card key={label} className="flex items-center gap-3 p-4">
            <span className={`flex size-9 shrink-0 items-center justify-center rounded-control ${tone}`}>
              <Icon aria-hidden="true" className="size-4" />
            </span>
            <div className="min-w-0">
              <p className="text-2xl font-semibold tabular-nums text-heading">{count ?? '—'}</p>
              <p className="text-xs leading-5 text-secondary">{label}</p>
            </div>
          </Card>
        ))}
      </div>
    </section>
  )
}
