import { Card, CardContent, CardHeader, ProgressBar } from '../ui'
import { formatCosineSimilarity, formatPercentage } from '../../lib/resultsUtils'
import type { MatchResultData } from '../../types/match'
import { MetricInfo } from './MetricInfo'

interface MatchBreakdownProps {
  result: MatchResultData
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
        <h2 className="text-base font-semibold tracking-tight text-heading">Match breakdown</h2>
        <p className="text-sm text-secondary">Coverage uses the skills classified in this job description.</p>
      </CardHeader>
      <CardContent className="grid gap-5">
        {result.warnings.filter((message) => /^(Inferred |AI classification unavailable)/.test(message))
          .map((message) => <p className="text-sm text-secondary" key={message}>{message}</p>)}
        {requiredCount + preferredCount === 0 && result.unclassified_skills.length > 0 && (
          <div className="grid gap-1 text-sm">
            <h3 className="font-semibold">Skill overlap</h3>
            <p>{result.matched_unclassified_skills.length} of {result.unclassified_skills.length} mentioned skills found in your resume.</p>
            <p className="text-secondary">Priority unclear for {result.unclassified_skills.join(', ')}.</p>
          </div>
        )}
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
            <div className="flex items-center gap-1">
              <h3 className="text-sm font-medium text-heading">Semantic similarity</h3>
              <MetricInfo label="semantic similarity">This compares the meaning of the resume and job description using text embeddings. The raw cosine value ranges from −1 to 1 and is not a probability.</MetricInfo>
            </div>
            <span className="font-semibold tabular-nums text-heading">{formatCosineSimilarity(result.semantic_similarity)}</span>
          </div>
          <p className="mt-1 text-xs leading-5 text-secondary">Raw cosine scale: −1 to 1. This value is not a probability or percentage.</p>
        </div>
      </CardContent>
    </Card>
  )
}

function CoverageMetric({ label, matched, total, percentage }: { label: string; matched: number; total: number; percentage: number | null }) {
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="flex items-center gap-1">
          <h3 className="text-sm font-medium text-heading">{label}</h3>
          <MetricInfo label={label.toLowerCase()}>{label === 'Required skills'
            ? 'This shows how many job skills classified as required were detected in the resume text.'
            : 'This shows how many job skills classified as preferred were detected in the resume text.'}</MetricInfo>
        </div>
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
