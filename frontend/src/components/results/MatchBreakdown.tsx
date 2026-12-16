import { Card, CardContent, CardHeader, CardTitle, ProgressBar } from '../ui'
import { formatCosineSimilarity, formatPercentage } from '../../lib/resultsUtils'
import type { MatchAnalysisResponse } from '../../types/match'

interface MatchBreakdownProps {
  result: MatchAnalysisResponse
}

function uniqueCount(skills: readonly string[]): number {
  return new Set(skills.map((skill) => skill.trim().toLowerCase()).filter(Boolean)).size
}

export function MatchBreakdown({ result }: MatchBreakdownProps) {
  const requiredCount = uniqueCount(result.required_skills)
  const preferredCount = uniqueCount(result.preferred_skills)
  const matchedRequired = uniqueCount(result.matched_required_skills)
  const matchedPreferred = uniqueCount(result.matched_preferred_skills)

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle>Match breakdown</CardTitle>
        <p className="text-sm text-secondary">Coverage uses the skills classified in this job description.</p>
      </CardHeader>
      <CardContent className="grid gap-5">
        <CoverageMetric
          label="Required skills"
          matched={matchedRequired}
          total={requiredCount}
          percentage={result.required_skill_coverage}
        />
        <CoverageMetric
          label="Preferred skills"
          matched={matchedPreferred}
          total={preferredCount}
          percentage={result.preferred_skill_coverage}
        />
        <div className="border-t border-border pt-4">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="text-sm font-medium text-heading">Semantic similarity</h3>
            <span className="font-semibold tabular-nums text-heading">{formatCosineSimilarity(result.semantic_similarity)}</span>
          </div>
          <p className="mt-1 text-xs leading-5 text-secondary">Cosine similarity compares embedding direction on a −1 to 1 scale. It is not a probability or a percentage.</p>
        </div>
        <ScoreCalculationDisclosure result={result} />
      </CardContent>
    </Card>
  )
}

function CoverageMetric({ label, matched, total, percentage }: { label: string; matched: number; total: number; percentage: number | null }) {
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-sm font-medium text-heading">{label}</h3>
        {percentage !== null && <span className="font-semibold tabular-nums text-heading">{formatPercentage(percentage)}</span>}
      </div>
      {total > 0 ? (
        <>
          <div className="flex items-baseline justify-between gap-3 text-xs text-secondary">
            <span>{matched} of {total} detected</span>
            {percentage === null && <span>Coverage unavailable</span>}
          </div>
          {percentage !== null && <ProgressBar value={percentage} label={`${label} coverage`} color="success" />}
        </>
      ) : (
        <p className="text-xs text-secondary">No {label.toLowerCase()} were classified in the job description.</p>
      )}
    </div>
  )
}

const componentNames: Record<string, string> = {
  required: 'Required skill coverage',
  preferred: 'Preferred skill coverage',
  semantic: 'Semantic score component',
}

function ScoreCalculationDisclosure({ result }: MatchBreakdownProps) {
  const weightEntries = Object.entries(result.effective_weights)
    .filter(([key, weight]) => Object.hasOwn(componentNames, key) && Number.isFinite(weight))
  const contributionEntries = Object.entries(result.weighted_contributions)
    .filter(([key, contribution]) => Object.hasOwn(componentNames, key) && Number.isFinite(contribution))

  return (
    <details className="group border-t border-border pt-4">
      <summary className="cursor-pointer list-none text-sm font-medium text-heading underline decoration-border underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent [&::-webkit-details-marker]:hidden">
        How is this score calculated?
      </summary>
      <div className="mt-3 space-y-3 text-xs leading-5 text-secondary">
        <p>The backend combines available required coverage, preferred coverage, and its semantic score component using the configured weights. Its default weights are 60%, 15%, and 25%, respectively.</p>
        <p>For the semantic component, the backend bounds cosine similarity to 0–1 and scales it to 0–100. When a component is unavailable, the backend renormalizes the remaining weights proportionally. If no required or preferred skills were classified, it reports no overall score.</p>
        {weightEntries.length > 0 ? (
          <div>
            <p className="font-medium text-heading">Effective weights used for this result</p>
            <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
              {weightEntries.map(([key, weight]) => <li key={key}>{componentNames[key]}: {(weight * 100).toFixed(1)}%</li>)}
            </ul>
          </div>
        ) : <p>Effective weights were not available for this result.</p>}
        {contributionEntries.length > 0 && (
          <div>
            <p className="font-medium text-heading">Weighted score contributions</p>
            <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
              {contributionEntries.map(([key, contribution]) => <li key={key}>{componentNames[key]}: {contribution.toFixed(2)} score points</li>)}
            </ul>
          </div>
        )}
      </div>
    </details>
  )
}
