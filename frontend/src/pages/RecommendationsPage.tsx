import { useState } from 'react'
import { ArrowLeft, ArrowRight, Clipboard, Lightbulb, MessageSquareText } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Alert, Badge, Button, Card, CardContent, CardHeader, Spinner } from '../components/ui'
import { useAnalysis } from '../context/useAnalysis'
import type { CareerRecommendations } from '../types/recommendations'

function uniqueCount(values: string[] | undefined): number {
  return new Set((values ?? []).map((value) => value.trim().toLocaleLowerCase()).filter(Boolean)).size
}

function copyableGuidance(recommendations: CareerRecommendations): string {
  const sections = [recommendations.career_assessment.trim()]
  if (recommendations.resume_improvements.length > 0) {
    sections.push(`Resume improvements\n${recommendations.resume_improvements.map((item) => `• ${item.suggestion}\n  ${item.rationale}`).join('\n')}`)
  }
  if (recommendations.learning_roadmap.length > 0) {
    sections.push(`Learning priorities\n${recommendations.learning_roadmap.map((item, index) => `${index + 1}. ${item.skill} (${item.requirement_type})\n   ${item.action}`).join('\n')}`)
  }
  if (recommendations.project_ideas.length > 0) {
    sections.push(`Project ideas\n${recommendations.project_ideas.map((item) => `${item.title}\n${item.description}${item.skills.length ? `\nSkills: ${item.skills.join(', ')}` : ''}`).join('\n\n')}`)
  }
  return sections.filter(Boolean).join('\n\n')
}

function RecommendationsPage() {
  const {
    result,
    recommendationInputAvailable,
    recommendationStatus,
    recommendationResult,
    recommendationError,
    recommendationHealth,
    recommendationHealthFailed,
    generateRecommendations,
    cancelRecommendationGeneration,
  } = useAnalysis()
  const [copyMessage, setCopyMessage] = useState<string | null>(null)
  const [externalAiConsent, setExternalAiConsent] = useState(false)
  const isLoading = recommendationStatus === 'checking' || recommendationStatus === 'generating'
  const recommendations = recommendationResult?.recommendations

  async function handleCopy() {
    if (!recommendations) return
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard is unavailable.')
      const text = copyableGuidance(recommendations)
      if (!text.trim()) {
        setCopyMessage('There is no guidance available to copy.')
        return
      }
      await navigator.clipboard.writeText(text)
      setCopyMessage('Guidance copied.')
    } catch {
      setCopyMessage('Copy is unavailable here. You can select and copy the guidance manually.')
    }
  }

  if (!result) {
    return (
      <section aria-labelledby="recommendations-heading" className="grid gap-6">
        <PageHeading />
        <div className="flex min-h-[280px] flex-col items-center justify-center border-t border-border px-4 py-12 text-center">
          <Lightbulb aria-hidden="true" className="size-6 text-muted" strokeWidth={1.5} />
          <h2 className="mt-4 text-base font-medium tracking-tight text-heading">Start with a resume analysis</h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-secondary">Career recommendations are based on a resume and target role analyzed in this session.</p>
          <Link to="/analyze" className="mt-5 inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-accent hover:bg-accent-background focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
            Start analysis<ArrowRight aria-hidden="true" className="size-4" />
          </Link>
          <Link to="/history" className="inline-flex min-h-9 items-center rounded-control px-3 text-sm font-medium text-secondary hover:text-heading">Open saved reports</Link>
        </div>
      </section>
    )
  }

  const requiredGapCount = uniqueCount(result.missing_required_skills)
  const preferredGapCount = uniqueCount(result.missing_preferred_skills)

  return (
    <section aria-labelledby="recommendations-heading" className="grid min-w-0 gap-6">
      <PageHeading />

      <Card>
        <CardContent className="grid gap-5 p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:p-5">
          <dl className="grid min-w-0 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <SummaryItem label="Target role" value={result.job_title?.trim() || 'Unspecified role'} />
            <SummaryItem label="Estimated match" value={result.overall_score === null ? 'Not available' : `${result.overall_score.toFixed(1)}%`} />
            <SummaryItem label="Required skill gaps" value={requiredGapCount.toString()} />
            <SummaryItem label="Preferred skill gaps" value={preferredGapCount.toString()} />
          </dl>
          <div className="flex flex-wrap gap-2">
            <Link to="/results" className="inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-secondary hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
              <ArrowLeft aria-hidden="true" className="size-4" />Back to results
            </Link>
            <Link to="/interview" className="inline-flex min-h-10 items-center gap-2 rounded-control border border-border px-3 text-sm font-medium text-heading hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
              Interview practice <MessageSquareText aria-hidden="true" className="size-4" />
            </Link>
            {result.saved_analysis && <Link to={`/history/${encodeURIComponent(result.saved_analysis.id)}`} className="inline-flex min-h-10 items-center gap-2 rounded-control border border-border px-3 text-sm font-medium text-heading hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">Saved guidance and practice</Link>}
          </div>
        </CardContent>
      </Card>
      <p className="-mt-4 text-xs leading-5 text-secondary">The match estimate is calculated by the backend and is not a hiring prediction. Recommendations do not change your score or skill classifications.</p>
      <label className="flex items-start gap-3 rounded-control border border-border bg-white p-4 text-sm text-heading"><input type="checkbox" checked={externalAiConsent} onChange={(event) => setExternalAiConsent(event.currentTarget.checked)} className="mt-0.5 size-4 accent-indigo-700"/><span>Allow Groq to process minimized career data if Groq is the configured provider.<span className="mt-1 block text-xs leading-5 text-secondary">Only a broad role category, match scores, skill names and skill-gap guidance are sent. Resume text, job description and answers are excluded. Leave unchecked for deterministic guidance when Groq is selected.</span></span></label>

      {!recommendationInputAvailable && (
        <Alert variant="warning" title="Original analysis inputs are unavailable">
          Start a new analysis to generate recommendations without uploading the resume again in this session.
        </Alert>
      )}

      {recommendationHealth?.ready && recommendationStatus === 'checking' && (
        <p className="text-sm text-secondary" role="status">{recommendationHealth.provider === 'groq' ? 'Groq is configured and external calls require your consent.' : recommendationHealth.provider === 'rule_based' ? 'Deterministic guidance is selected.' : 'Local recommendation service is ready.'}</p>
      )}
      {recommendationHealthFailed && isLoading && (
        <Alert variant="information" title="Availability could not be confirmed">
          The request will continue; deterministic guidance remains available if the selected provider is not ready.
        </Alert>
      )}
      {recommendationHealth && !recommendationHealth.ready && isLoading && (
            <Alert variant="warning" title="The selected AI provider may be unavailable">
              Continuing with the request. The backend may return deterministic guidance instead.
        </Alert>
      )}

      {isLoading && (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-control border border-border bg-white px-4 py-4" aria-busy="true">
          <div className="flex items-start gap-3">
            <Spinner label="Preparing career recommendations" />
            <div role="status" aria-live="polite">
              <p className="text-sm font-medium text-heading">Preparing your recommendations…</p>
              <p className="mt-1 text-xs leading-5 text-secondary">Local AI generation may take a little longer on the first request.</p>
            </div>
          </div>
          <Button variant="outline" onClick={cancelRecommendationGeneration}>Cancel request</Button>
        </div>
      )}

      {recommendationStatus === 'cancelled' && (
        <Alert variant="information" title="Stopped waiting for recommendations">
          The browser request was cancelled. The backend may continue local model work until its request finishes.
        </Alert>
      )}
      {recommendationError && (
        <Alert variant="error" title="Recommendations could not be generated">{recommendationError}</Alert>
      )}

      {!recommendationResult && recommendationInputAvailable && !isLoading && (
        <div className="grid gap-3 border-t border-border pt-5">
          <p className="max-w-xl text-sm leading-6 text-secondary">Recommendations use the same resume and job details as this analysis. Generation starts only when you choose the action.</p>
          <Button loading={isLoading} onClick={() => { setCopyMessage(null); void generateRecommendations(externalAiConsent) }} trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />}>
            Generate recommendations
          </Button>
        </div>
      )}

      {recommendationResult && recommendations && (
        <div className="grid min-w-0 gap-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={recommendations.source === 'rule_based_fallback' ? 'warning' : 'success'}>
                {recommendations.source === 'groq' ? 'Groq AI guidance' : recommendations.source === 'ollama' ? 'Ollama AI guidance' : 'Rule-based guidance'}
              </Badge>
              {recommendationStatus === 'partial' && <Badge variant="neutral">Partial output</Badge>}
              {recommendations.generation_time_seconds !== null && <span className="text-xs text-muted">Generated in {recommendations.generation_time_seconds.toFixed(1)} seconds</span>}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" icon={<Clipboard aria-hidden="true" className="size-4" />} onClick={() => void handleCopy()}>Copy guidance</Button>
              {!isLoading && recommendationInputAvailable && <Button variant="secondary" trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />} onClick={() => { setCopyMessage(null); void generateRecommendations(externalAiConsent) }}>Regenerate</Button>}
            </div>
          </div>

          {copyMessage && <p role="status" className="text-sm text-secondary">{copyMessage}</p>}
          {recommendations.source === 'rule_based_fallback' && (
            <Alert variant="warning" title="AI generation was unavailable or could not be validated">
              These suggestions were produced by deterministic backend rules, not Ollama. Review them before acting.
            </Alert>
          )}
          {recommendations.available && recommendations.source !== 'rule_based_fallback' && (
            <p className="text-xs leading-5 text-secondary">Generated by {recommendations.source === 'groq' ? 'Groq' : 'local Ollama'}. Review suggestions for fit and accuracy before acting.</p>
          )}
          {recommendationResult.warnings.length > 0 && (
            <div className="grid gap-2">
              {recommendationResult.warnings.map((warning, index) => <Alert key={`${index}-${warning}`} variant="information" title="Analysis note">{warning}</Alert>)}
            </div>
          )}

          {recommendations.career_assessment.trim() && (
            <Card>
              <CardHeader><h2 className="text-base font-semibold text-heading">Career assessment</h2></CardHeader>
              <CardContent><p className="break-words text-sm leading-7 text-secondary">{recommendations.career_assessment}</p></CardContent>
            </Card>
          )}

          {recommendations.learning_roadmap.length > 0 && (
            <Card>
              <CardHeader>
                <h2 className="text-base font-semibold text-heading">Learning priorities</h2>
                <p className="mt-1 text-sm text-secondary">Ordered by the backend’s skill-gap analysis.</p>
              </CardHeader>
              <CardContent>
                <ol className="grid gap-0 divide-y divide-border">
                  {recommendations.learning_roadmap.map((item, index) => (
                    <li key={`${item.requirement_type}-${item.skill}`} className="grid min-w-0 grid-cols-[2rem_minmax(0,1fr)] gap-3 py-4 first:pt-0 last:pb-0">
                      <span aria-hidden="true" className="flex size-8 items-center justify-center rounded-full bg-subtle text-xs font-semibold tabular-nums text-secondary">{index + 1}</span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="break-words text-sm font-semibold text-heading">{item.skill}</h3>
                          <Badge variant={item.priority === 'high' ? 'warning' : 'neutral'}>{item.requirement_type === 'required' ? 'Required' : 'Preferred'}</Badge>
                        </div>
                        <p className="mt-1 break-words text-sm leading-6 text-secondary">{item.action}</p>
                        {item.reason.trim() && <p className="mt-1 break-words text-xs leading-5 text-muted">{item.reason}</p>}
                        {item.suggested_foundations.length > 0 && <p className="mt-2 break-words text-xs leading-5 text-secondary">Foundations: {item.suggested_foundations.join(', ')}</p>}
                      </div>
                    </li>
                  ))}
                </ol>
              </CardContent>
            </Card>
          )}

          {recommendations.resume_improvements.length > 0 && (
            <Card>
              <CardHeader><h2 className="text-base font-semibold text-heading">Resume improvement guidance</h2></CardHeader>
              <CardContent>
                <ul className="grid gap-4">
                  {recommendations.resume_improvements.map((item, index) => (
                    <li key={`${index}-${item.suggestion}`} className="border-l-2 border-emerald-800/20 pl-4">
                      <p className="break-words text-sm font-medium leading-6 text-heading">{item.suggestion}</p>
                      <p className="mt-1 break-words text-sm leading-6 text-secondary">{item.rationale}</p>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}

          {recommendations.project_ideas.length > 0 && (
            <Card>
              <CardHeader><h2 className="text-base font-semibold text-heading">Practical project ideas</h2></CardHeader>
              <CardContent className="grid gap-4 md:grid-cols-2">
                {recommendations.project_ideas.map((project, index) => (
                  <article key={`${index}-${project.title}`} className="min-w-0 rounded-control border border-border p-4">
                    <h3 className="break-words text-sm font-semibold text-heading">{project.title}</h3>
                    <p className="mt-2 break-words text-sm leading-6 text-secondary">{project.description}</p>
                    {project.skills.length > 0 && <p className="mt-3 break-words text-xs leading-5 text-muted">Related skills: {project.skills.join(', ')}</p>}
                  </article>
                ))}
              </CardContent>
            </Card>
          )}

          {recommendationStatus === 'partial' && (
            <Alert variant="information" title="Some recommendation sections were not included">
              Only content returned by the recommendation service is shown. No missing sections have been filled in by the frontend.
            </Alert>
          )}
        </div>
      )}

    </section>
  )
}

function PageHeading() {
  return (
    <header>
      <h1 id="recommendations-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Career recommendations</h1>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Explore learning priorities and practical next steps for your target role.</p>
    </header>
  )
}

function SummaryItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 border-l border-border pl-3 first:border-0 first:pl-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 break-words text-sm font-medium text-heading">{value}</dd>
    </div>
  )
}

export default RecommendationsPage
