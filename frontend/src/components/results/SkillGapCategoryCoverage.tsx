import { Card, CardContent, CardHeader, ProgressBar } from '../ui'
import { getCategoryCoverage } from '../../lib/skillGapUtils'
import type { MatchAnalysisResponse } from '../../types/match'

export function SkillGapCategoryCoverage({ result }: { result: MatchAnalysisResponse }) {
  const categories = getCategoryCoverage(result)

  return (
    <Card>
      <CardHeader>
        <div>
          <h2 className="text-base font-semibold tracking-tight text-heading">Coverage by job-skill category</h2>
          <p className="mt-1 text-sm text-secondary">Share of the job description’s skills detected in your resume, grouped by the backend category.</p>
        </div>
      </CardHeader>
      <CardContent>
        {categories === null ? (
          <p className="text-sm text-secondary">Category coverage was not available in this analysis.</p>
        ) : categories.length === 0 ? (
          <p className="text-sm text-secondary">No comparable job skills were reported by category.</p>
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2">
            {categories.map((category) => (
              <li key={category.id}>
                <ProgressBar
                  value={category.percentage}
                  label={`${category.label} · ${category.matched} of ${category.total}`}
                  color="success"
                  showPercentage
                />
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs leading-5 text-secondary">Counts include only recognized job skills assigned to each category. Unrelated skills from the resume are not part of these totals.</p>
      </CardContent>
    </Card>
  )
}
