import { getContributionChartData } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'

const colors = {
  required: 'bg-zinc-800',
  preferred: 'bg-emerald-700',
  semantic: 'bg-slate-500',
} as const

export function ScoreContributionChart({ result }: { result: MatchAnalysisResponse }) {
  const chartData = getContributionChartData(result)
  if (!chartData.available) {
    return <p className="rounded-control bg-subtle/70 px-3.5 py-3 text-sm text-secondary">{chartData.unavailableReason} The score explanation table remains available below.</p>
  }

  const accessibleSummary = chartData.metrics
    .map((metric) => `${metric.label}: ${metric.contribution?.toFixed(2) ?? 'unavailable'} percentage points`)
    .join('. ')

  return (
    <figure className="grid gap-3">
      <figcaption>
        <h3 className="text-sm font-semibold text-heading">Score contributions</h3>
        <p className="mt-1 text-xs leading-5 text-secondary">Each segment is the backend’s returned contribution toward the overall score, measured in percentage points.</p>
      </figcaption>
      <div
        role="img"
        aria-label={`Stacked score contribution chart. ${accessibleSummary}${chartData.remainingCapacity !== null ? `. Remaining capacity to 100 points: ${chartData.remainingCapacity.toFixed(2)} percentage points` : ''}.`}
        className="flex h-5 w-full overflow-hidden rounded-full bg-subtle"
      >
        {chartData.metrics.map((metric) => (
          <span
            key={metric.id}
            className={`${colors[metric.id]} h-full shrink-0`}
            style={{ width: `${metric.contribution ?? 0}%` }}
          />
        ))}
        {chartData.remainingCapacity !== null && chartData.remainingCapacity > 0 && (
          <span className="h-full shrink-0 bg-subtle" style={{ width: `${chartData.remainingCapacity}%` }} />
        )}
      </div>
      <ul aria-label="Score contribution legend" className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
        {chartData.metrics.map((metric) => (
          <li key={metric.id} className="flex min-w-0 items-center justify-between gap-3 text-xs">
            <span className="flex min-w-0 items-center gap-2 text-secondary">
              <span aria-hidden="true" className={`size-2.5 shrink-0 rounded-sm ${colors[metric.id]}`} />
              <span className="truncate">{metric.label}</span>
            </span>
            <span className="shrink-0 font-medium tabular-nums text-heading">{metric.contribution?.toFixed(2) ?? '—'} pp</span>
          </li>
        ))}
        {chartData.remainingCapacity !== null && (
          <li className="flex min-w-0 items-center justify-between gap-3 text-xs">
            <span className="flex min-w-0 items-center gap-2 text-secondary">
              <span aria-hidden="true" className="size-2.5 shrink-0 rounded-sm border border-border bg-subtle" />
              <span>Remaining score capacity</span>
            </span>
            <span className="shrink-0 font-medium tabular-nums text-heading">{chartData.remainingCapacity.toFixed(2)} pp</span>
          </li>
        )}
      </ul>
      <p className="text-xs leading-5 text-muted">The backend rounds the overall score and each contribution independently to two decimal places, so their displayed totals can differ by up to 0.02 points.</p>
      <span className="sr-only">{accessibleSummary}</span>
    </figure>
  )
}
