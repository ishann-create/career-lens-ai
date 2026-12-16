import { formatPercentage } from '../../lib/resultsUtils'
import { getScoreMetricDetails } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'

export function ScoringBreakdownTable({ result }: { result: MatchAnalysisResponse }) {
  const metrics = getScoreMetricDetails(result)
  const contributionTotal = metrics.reduce((sum, metric) => sum + (metric.contribution ?? 0), 0)
  const hasContributions = metrics.some((metric) => metric.contribution !== null)
  const difference = result.overall_score === null ? null : Math.abs(contributionTotal - result.overall_score)
  const weightsWereRedistributed = result.overall_score !== null
    && metrics.some((metric) => metric.input === null)
    && Math.abs(metrics.reduce((sum, metric) => sum + (metric.effectiveWeight ?? 0), 0) - 1) <= 0.0001

  return (
    <div className="grid gap-3">
      <div>
        <h3 className="text-sm font-semibold text-heading">Scoring breakdown</h3>
        <p className="mt-1 text-xs leading-5 text-secondary">The backend sums each available 0–100 input multiplied by its effective weight. Contributions are shown in percentage points. Default weights are 60% required, 15% preferred, and 25% semantic; the effective weights below reflect this analysis. Raw cosine stays separate from its normalized scoring input.</p>
      </div>
      <div className="overflow-x-auto rounded-control border border-border">
        <table className="w-full min-w-[620px] border-collapse text-left text-xs">
          <caption className="sr-only">Effective weights, scoring inputs and contributions returned by the backend</caption>
          <thead className="bg-subtle/70 text-muted">
            <tr>
              <th scope="col" className="px-3 py-2.5 font-medium">Metric</th>
              <th scope="col" className="px-3 py-2.5 font-medium">Effective weight</th>
              <th scope="col" className="px-3 py-2.5 font-medium">Scoring input</th>
              <th scope="col" className="px-3 py-2.5 font-medium">Contribution</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {metrics.map((metric) => (
              <tr key={metric.id}>
                <th scope="row" className="px-3 py-3 font-medium text-heading">{metric.label}</th>
                <td className="px-3 py-3 tabular-nums text-secondary">{metric.effectiveWeight === null ? 'Unavailable' : `${(metric.effectiveWeight * 100).toFixed(2)}%`}</td>
                <td className="px-3 py-3 text-secondary">
                  {metric.input === null ? 'Unavailable' : formatPercentage(metric.input)}
                  {metric.id === 'semantic' && metric.rawCosine !== null && (
                    <span className="mt-0.5 block text-[11px] text-muted">Raw cosine: {metric.rawCosine.toFixed(3)} (−1 to 1)</span>
                  )}
                </td>
                <td className="px-3 py-3 tabular-nums text-secondary">{metric.contribution === null ? 'Unavailable' : `${metric.contribution.toFixed(2)} pp`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-t border-border pt-3 text-sm">
        <span className="font-medium text-heading">Overall estimated match</span>
        <span className="font-semibold tabular-nums text-heading">{formatPercentage(result.overall_score)}</span>
      </div>
      <p className="text-xs leading-5 text-secondary">Scoring version: {result.scoring_version}. {hasContributions && difference !== null && difference > 0 ? `Returned contributions total ${contributionTotal.toFixed(2)} points; the displayed overall score differs by ${difference.toFixed(2)} points because each value is rounded by the backend.` : 'The displayed contribution values are rounded to two decimal places by the backend.'}</p>
      {weightsWereRedistributed && (
        <p className="text-xs leading-5 text-secondary">The backend renormalized effective weights because one or more score components were unavailable.</p>
      )}
    </div>
  )
}
