import { lazy, Suspense, useState } from 'react'
import { MatchBreakdown } from '../components/results/MatchBreakdown'
import { MatchScoreChart } from '../components/results/MatchScoreChart'
import { MetricInfo } from '../components/results/MetricInfo'
import { ResultsEmptyState } from '../components/results/ResultsEmptyState'
import { ResultsHeader } from '../components/results/ResultsHeader'
import { ScoreInsights } from '../components/results/ScoreInsights'
import { SkillComparison } from '../components/results/SkillComparison'
import { SkillSummary } from '../components/results/SkillSummary'
import { SkillGapAnalysis } from '../components/results/SkillGapAnalysis'
import { Card, CardContent } from '../components/ui'
import { useAnalysis } from '../context/useAnalysis'

const SkillDistributionChart = lazy(() => import('../components/results/SkillDistributionChart').then((module) => ({ default: module.SkillDistributionChart })))

function ResultsPage() {
  const { result } = useAnalysis()
  const [activeSection, setActiveSection] = useState<'overview' | 'gaps'>('overview')

  if (!result) {
    return (
      <section aria-labelledby="results-heading" className="grid gap-6">
        <div>
          <h1 id="results-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Analysis results</h1>
        </div>
        <ResultsEmptyState />
      </section>
    )
  }

  return (
    <section aria-labelledby="results-heading" className="grid gap-6">
      <ResultsHeader result={result} />
      <nav aria-label="Analysis result sections" className="flex flex-wrap gap-2 border-b border-border pb-3">
        {[
          { value: 'overview' as const, label: 'Overview' },
          { value: 'gaps' as const, label: 'Skill gaps' },
        ].map(({ value, label }) => (
          <button key={value} type="button" aria-pressed={activeSection === value} onClick={() => setActiveSection(value)} className={`min-h-10 rounded-control px-4 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${activeSection === value ? 'bg-heading text-white' : 'text-secondary hover:bg-subtle hover:text-heading'}`}>
            {label}
          </button>
        ))}
      </nav>
      {activeSection === 'overview' ? (
        <div className="grid gap-6">
          <div className="grid gap-4 lg:grid-cols-[minmax(250px,0.38fr)_minmax(0,0.62fr)]">
            <Card className="flex flex-col justify-center">
              <CardContent className="grid justify-items-center gap-3 pt-5 sm:pt-6">
                <div className="flex items-center gap-1">
                  <h2 className="text-sm font-semibold text-heading">Estimated match</h2>
                  <MetricInfo label="overall estimated match">The backend combines available coverage and semantic inputs using the effective weights shown in Score insights.</MetricInfo>
                </div>
                <MatchScoreChart score={result.overall_score} />
                <p className="max-w-xs text-center text-xs leading-5 text-secondary">
                  This estimates resume alignment with the job description. It does not predict hiring outcomes or represent an official ATS score.
                </p>
              </CardContent>
            </Card>
            <MatchBreakdown result={result} />
          </div>
          <ScoreInsights result={result} />
          <SkillSummary result={result} />
          <Suspense fallback={<p role="status" className="text-sm text-secondary">Loading skill distribution…</p>}>
            <SkillDistributionChart result={result} />
          </Suspense>
          <SkillComparison result={result} />
        </div>
      ) : <SkillGapAnalysis result={result} />}
      {result.warnings.length > 0 && (
        <Card className="p-5 sm:p-6">
          <h2 className="text-sm font-semibold text-heading">Analysis notes</h2>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-secondary">
            {result.warnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}
          </ul>
        </Card>
      )}
    </section>
  )
}

export default ResultsPage
