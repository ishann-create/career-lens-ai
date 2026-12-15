import { ArrowRight, ChartNoAxesColumn } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge, Card, CardContent, CardHeader, CardTitle, ProgressBar } from '../components/ui'
import { useAnalysis } from '../context/useAnalysis'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'

function ResultsPage() {
  const { result, clearAnalysis } = useAnalysis()

  if (!result) {
    return (
      <section aria-labelledby="results-heading">
        <div className="mb-8">
          <h1 id="results-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Analysis results</h1>
        </div>
        <WorkspaceEmptyState
          icon={ChartNoAxesColumn}
          title="No results yet"
          description="Your analysis results will appear here after you compare a resume with a job description. Results are held in memory and are cleared when this page is refreshed."
          actionLabel="Start analysis"
          actionTo="/analyze"
        />
      </section>
    )
  }

  function startNewAnalysis() {
    clearAnalysis()
  }

  return (
    <section aria-labelledby="results-heading" className="grid gap-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 id="results-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Analysis results</h1>
          <p className="mt-2 text-sm text-secondary">Resume alignment for {result.job_title?.trim() || 'the supplied job description'}.</p>
        </div>
        <Link to="/analyze" onClick={startNewAnalysis} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control bg-primary px-3.5 text-sm font-medium text-white transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          New analysis <ArrowRight aria-hidden="true" className="size-4" />
        </Link>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Estimated match</CardTitle>
              <p className="mt-1 text-sm text-secondary">An estimate of resume and job alignment, not a hiring probability.</p>
            </div>
            <Badge variant={result.overall_score === null ? 'neutral' : 'success'}>{result.score_status.replaceAll('_', ' ')}</Badge>
          </div>
        </CardHeader>
        <CardContent>
          {result.overall_score !== null ? (
            <div className="grid gap-2">
              <div className="flex items-end justify-between gap-4">
                <span className="text-3xl font-semibold tracking-tight text-heading">{result.overall_score.toFixed(1)}%</span>
                <span className="text-xs text-muted">Scoring version {result.scoring_version}</span>
              </div>
              <ProgressBar value={result.overall_score} label="Overall estimated match" color="success" />
            </div>
          ) : (
            <p className="text-sm text-secondary">An overall score is unavailable because the backend could not calculate one from the available requirements.</p>
          )}
          <p className="mt-4 text-xs leading-5 text-secondary">{result.disclaimer}</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Match details</CardTitle></CardHeader>
        <CardContent className="grid gap-5 sm:grid-cols-2">
          {result.required_skill_coverage !== null && <ProgressBar value={result.required_skill_coverage} label="Required skill coverage" color="primary" showPercentage />}
          {result.preferred_skill_coverage !== null && <ProgressBar value={result.preferred_skill_coverage} label="Preferred skill coverage" color="success" showPercentage />}
          {result.semantic_similarity !== null && (
            <div className="sm:col-span-2">
              <p className="text-sm font-medium text-heading">Semantic similarity</p>
              <p className="mt-1 text-lg font-semibold tabular-nums text-heading">{result.semantic_similarity.toFixed(3)} <span className="text-xs font-normal text-secondary">cosine scale: −1 to 1</span></p>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <SkillList title="Matched required skills" skills={result.matched_required_skills} emptyMessage="No required skills were matched." />
        <SkillList title="Missing required skills" skills={result.missing_required_skills} emptyMessage="No required skill gaps were reported." />
        <SkillList title="Matched preferred skills" skills={result.matched_preferred_skills} emptyMessage="No preferred skills were matched." />
        <SkillList title="Missing preferred skills" skills={result.missing_preferred_skills} emptyMessage="No preferred skill gaps were reported." />
      </div>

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

function SkillList({ title, skills, emptyMessage }: { title: string; skills: string[]; emptyMessage: string }) {
  return (
    <Card>
      <CardHeader><CardTitle>{title}</CardTitle></CardHeader>
      <CardContent>
        {skills.length ? (
          <ul className="flex flex-wrap gap-2">
            {skills.map((skill) => <li key={skill}><Badge variant="neutral">{skill}</Badge></li>)}
          </ul>
        ) : <p className="text-sm text-secondary">{emptyMessage}</p>}
      </CardContent>
    </Card>
  )
}

export default ResultsPage
