import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { Card, CardContent, CardHeader } from '../ui'
import { getSkillDistribution } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'

const distributionColors = {
  matched: '#047857',
  requiredGaps: '#3f3f46',
  preferredGaps: '#94a3b8',
} as const

export function SkillDistributionChart({ result }: { result: MatchAnalysisResponse }) {
  const distribution = getSkillDistribution(result)

  if (!distribution.available) {
    return (
      <Card>
      <CardHeader><h2 className="text-base font-semibold tracking-tight text-heading">Classified job skills</h2></CardHeader>
        <CardContent><p className="text-sm text-secondary">Skill classification data is unavailable for this analysis.</p></CardContent>
      </Card>
    )
  }

  const distributionLegend = [
    { name: 'Matched skills', value: distribution.matched ?? 0, color: distributionColors.matched },
    { name: 'Required skills not detected', value: distribution.requiredGaps ?? 0, color: distributionColors.requiredGaps },
    { name: 'Preferred skills not detected', value: distribution.preferredGaps ?? 0, color: distributionColors.preferredGaps },
  ]
  const chartData = distributionLegend.filter((item) => item.value > 0)
  const total = distribution.total ?? 0

  return (
    <Card>
      <CardHeader>
        <h2 className="text-base font-semibold tracking-tight text-heading">Classified job skills</h2>
        <p className="text-sm text-secondary">A count of classified requirements, separate from the overall match score.</p>
      </CardHeader>
      <CardContent>
        {total > 0 ? (
          <div className="grid items-center gap-4 sm:grid-cols-[minmax(160px,190px)_1fr]">
            <div className="relative mx-auto h-[190px] w-full max-w-[190px]" aria-label={`Donut chart of ${total} classified job skills`}>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={chartData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={57}
                    outerRadius={82}
                    stroke="none"
                    isAnimationActive={false}
                  >
                    {chartData.map((item) => <Cell key={item.name} fill={item.color} />)}
                  </Pie>
                  <Tooltip
                    formatter={(value, name) => [`${value ?? 0} skills`, name]}
                    contentStyle={{ borderColor: 'var(--cl-border)', borderRadius: '0.5rem', fontSize: '12px' }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center" aria-hidden="true">
                <span className="text-2xl font-semibold tabular-nums text-heading">{total}</span>
                <span className="text-[11px] text-secondary">classified skills</span>
              </div>
            </div>
            <ul aria-label="Skill distribution legend" className="grid gap-3">
              {distributionLegend.map((item) => (
                <li key={item.name} className="flex items-center justify-between gap-3 text-sm">
                  <span className="flex min-w-0 items-center gap-2 text-secondary">
                    <span aria-hidden="true" className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: item.color }} />
                    <span>{item.name}</span>
                  </span>
                  <span className="shrink-0 font-medium tabular-nums text-heading">{item.value}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="rounded-control bg-subtle/70 px-3.5 py-3 text-sm text-secondary">No required or preferred job skills were classified, so there is no distribution to chart.</p>
        )}
        <p className="mt-4 text-xs leading-5 text-muted">Unclassified skill mentions are excluded. {distribution.unclassifiedExcluded ? `${distribution.unclassifiedExcluded} unclassified ${distribution.unclassifiedExcluded === 1 ? 'skill is' : 'skills are'} excluded.` : 'No unclassified skills are included in this distribution.'}</p>
        {total > 0 && <p className="sr-only">Matched: {distribution.matched}. Required skills not detected: {distribution.requiredGaps}. Preferred skills not detected: {distribution.preferredGaps}. Total classified job skills: {total}.</p>}
      </CardContent>
    </Card>
  )
}
