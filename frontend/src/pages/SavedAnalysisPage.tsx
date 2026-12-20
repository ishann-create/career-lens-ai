import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Download, FilePlus2, MessageSquareText, Trash2 } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AnalysisHistoryApiError, fetchSavedAnalysis } from '../api/analyses'
import { MatchBreakdown } from '../components/results/MatchBreakdown'
import { MetricInfo } from '../components/results/MetricInfo'
import { ScoreInsights } from '../components/results/ScoreInsights'
import { SkillComparison } from '../components/results/SkillComparison'
import { SkillGapCategoryCoverage } from '../components/results/SkillGapCategoryCoverage'
import { SkillSummary } from '../components/results/SkillSummary'
import { MatchScoreChart } from '../components/results/MatchScoreChart'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader } from '../components/ui/Card'
import { Spinner } from '../components/ui/Spinner'
import { useAuth } from '../context/useAuth'
import type { SavedAnalysisDetail as SavedAnalysis } from '../types/savedAnalysis'
import { createSavedInterview, deletePersistentInterview, deleteSavedRecommendation, generateSavedRecommendations, listSavedInterviews, listSavedRecommendations, SavedGuidanceError, type PersistentInterviewSession, type SavedRecommendation } from '../api/savedGuidance'
import { Badge } from '../components/ui/Badge'
import { PdfExportDialog } from '../features/pdf/PdfExportDialog'
import type { PdfRecommendationOption } from '../features/pdf/pdfTypes'

function dateLabel(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

interface SavedGuidanceState {
  key: string
  recommendations: SavedRecommendation[]
  sessions: PersistentInterviewSession[]
  error: string | null
}

export default function SavedAnalysisPage() {
  const { analysisId = '' } = useParams<{ analysisId: string }>()
  const navigate = useNavigate()
  const { user } = useAuth()
  const [loadState, setLoadState] = useState<{ key: string; analysis: SavedAnalysis | null; error: string | null } | null>(null)
  const [retry, setRetry] = useState(0)
  const [guidanceState, setGuidanceState] = useState<SavedGuidanceState | null>(null)
  const [guidanceBusy, setGuidanceBusy] = useState(false)
  const [difficulty, setDifficulty] = useState<'beginner' | 'intermediate' | 'advanced'>('intermediate')
  const [questionCount, setQuestionCount] = useState(3)
  const [includeAnswers, setIncludeAnswers] = useState(true)
  const [externalAiConsent, setExternalAiConsent] = useState(false)
  const [copyMessage, setCopyMessage] = useState<string | null>(null)
  const [exportForKey, setExportForKey] = useState<string | null>(null)
  const guidanceController = useRef<AbortController | null>(null)
  const requestKey = `${user?.id ?? ''}:${analysisId}:${retry}`

  useEffect(() => {
    const controller = new AbortController()
    void fetchSavedAnalysis(analysisId, controller.signal)
      .then((saved) => setLoadState({ key: requestKey, analysis: saved, error: null }))
      .catch((requestError: unknown) => {
        if (controller.signal.aborted) return
        setLoadState({
          key: requestKey,
          analysis: null,
          error: requestError instanceof AnalysisHistoryApiError ? requestError.message : 'This saved analysis could not be loaded.',
        })
      })
    return () => controller.abort()
  }, [analysisId, requestKey])

  useEffect(() => {
    const controller = new AbortController()
    guidanceController.current?.abort()
    void Promise.allSettled([
      listSavedRecommendations(analysisId, controller.signal),
      listSavedInterviews(analysisId, controller.signal),
    ]).then(([recommendationResult, interviewResult]) => {
      if (controller.signal.aborted) return
      const failures = [recommendationResult, interviewResult].filter((item) => item.status === 'rejected')
      const firstFailure = failures[0]
      setGuidanceState({
        key: `${user?.id ?? ''}:${analysisId}`,
        recommendations: recommendationResult.status === 'fulfilled' ? recommendationResult.value : [],
        sessions: interviewResult.status === 'fulfilled' ? interviewResult.value : [],
        error: firstFailure?.status === 'rejected'
          ? firstFailure.reason instanceof SavedGuidanceError ? firstFailure.reason.message : 'Some saved preparation could not be loaded.'
          : null,
      })
    })
    return () => { controller.abort(); guidanceController.current?.abort() }
  }, [analysisId, user?.id])

  async function createRecommendations() {
    if (guidanceController.current) return
    const controller = new AbortController(); guidanceController.current = controller
    setGuidanceBusy(true)
    try {
      const generated = await generateSavedRecommendations(analysisId, controller.signal, externalAiConsent)
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, recommendations: [generated, ...current.recommendations.filter((item) => item.id !== generated.id)], error: null }
        : current)
    } catch (requestError) {
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, error: controller.signal.aborted ? 'Stopped waiting for generation. The server may finish saving this attempt.' : requestError instanceof SavedGuidanceError ? requestError.message : 'Recommendations could not be saved.' }
        : current)
    } finally { guidanceController.current = null; setGuidanceBusy(false) }
  }

  async function removeRecommendation(item: SavedRecommendation) {
    if (!window.confirm('Delete this saved recommendation version?')) return
    setGuidanceBusy(true)
    try {
      await deleteSavedRecommendation(item.id)
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, recommendations: current.recommendations.filter((candidate) => candidate.id !== item.id) }
        : current)
    }
    catch (requestError) {
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, error: requestError instanceof SavedGuidanceError ? requestError.message : 'Recommendation could not be deleted.' }
        : current)
    }
    finally { setGuidanceBusy(false) }
  }

  async function copyRecommendation(item: SavedRecommendation) {
    const content = item.recommendations
    const text = [content.career_assessment,
      ...content.resume_improvements.map((entry) => `• ${entry.suggestion}\n  ${entry.rationale}`),
      ...content.learning_roadmap.map((entry) => `${entry.skill}: ${entry.action}`),
      ...content.project_ideas.map((entry) => `${entry.title}\n${entry.description}`),
    ].join('\n\n')
    try { await navigator.clipboard.writeText(text); setCopyMessage('Saved guidance copied.') }
    catch { setCopyMessage('Copy is unavailable here. Select and copy the guidance manually.') }
  }

  async function createInterview() {
    if (guidanceController.current) return
    const controller = new AbortController(); guidanceController.current = controller
    setGuidanceBusy(true)
    try {
      const created = await createSavedInterview(analysisId, { difficulty, question_count: questionCount, include_answers: includeAnswers, external_ai_consent: externalAiConsent }, controller.signal)
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, sessions: [created, ...current.sessions], error: null }
        : current)
      navigate(`/interview-sessions/${created.id}`)
    } catch (requestError) {
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, error: controller.signal.aborted ? 'Stopped waiting for generation. The server may finish saving this session.' : requestError instanceof SavedGuidanceError ? requestError.message : 'Interview questions could not be saved.' }
        : current)
    } finally { guidanceController.current = null; setGuidanceBusy(false) }
  }

  function cancelGeneration() { guidanceController.current?.abort() }

  async function removeInterview(session: PersistentInterviewSession) {
    if (!window.confirm('Delete this interview session and its saved answers?')) return
    setGuidanceBusy(true)
    try {
      await deletePersistentInterview(session.id)
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, sessions: current.sessions.filter((item) => item.id !== session.id) }
        : current)
    }
    catch (requestError) {
      setGuidanceState((current) => current?.key === `${user?.id ?? ''}:${analysisId}`
        ? { ...current, error: requestError instanceof SavedGuidanceError ? requestError.message : 'Interview session could not be deleted.' }
        : current)
    }
    finally { setGuidanceBusy(false) }
  }

  const currentState = loadState?.key === requestKey ? loadState : null
  const guidanceKey = `${user?.id ?? ''}:${analysisId}`
  const guidanceData = guidanceState?.key === guidanceKey ? guidanceState : null
  const recommendations = guidanceData?.recommendations ?? []
  const sessions = guidanceData?.sessions ?? []
  const guidanceError = guidanceData?.error ?? null
  const guidanceLoaded = guidanceData !== null
  const exportOpen = exportForKey === requestKey
  const analysis = currentState?.analysis ?? null
  const error = currentState?.error ?? null
  const loading = currentState === null

  const recommendationOptions: PdfRecommendationOption[] = (guidanceLoaded ? recommendations : []).map((item, index) => ({
    id: item.id,
    label: `Version ${recommendations.length - index} · ${item.source === 'groq' ? 'Groq' : item.source === 'ollama' ? 'Ollama' : 'Rule-based'} · ${dateLabel(item.created_at)}`,
    createdAt: item.created_at,
    recommendations: item.recommendations,
  }))

  if (loading) return <div role="status" className="grid min-h-64 place-items-center"><span className="flex items-center gap-3 text-sm text-secondary"><Spinner size="small" />Loading saved analysis…</span></div>
  if (error || !analysis) return <section className="mx-auto grid max-w-xl gap-5" aria-labelledby="saved-analysis-error"><h1 id="saved-analysis-error" className="text-2xl font-semibold text-heading">Saved analysis unavailable</h1><Alert variant="error" title="Could not open this report">{error ?? 'The saved report is unavailable.'}</Alert><div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => setRetry((value) => value + 1)}>Try again</Button><Link to="/history" className="inline-flex min-h-10 items-center gap-2 rounded-control border border-border px-3.5 text-sm font-medium text-heading hover:bg-subtle"><ArrowLeft aria-hidden="true" className="size-4" />Back to history</Link></div></section>

  return (
    <section className="grid gap-6" aria-labelledby="saved-analysis-heading">
      <header className="grid gap-4 border-b border-border pb-5 sm:flex sm:items-end sm:justify-between">
        <div className="min-w-0"><Link to="/history" className="inline-flex min-h-9 items-center gap-2 rounded-control text-sm font-medium text-secondary hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"><ArrowLeft aria-hidden="true" className="size-4" />Back to history</Link><p className="mt-4 text-sm font-medium text-accent">Saved report · {dateLabel(analysis.created_at)}</p><h1 id="saved-analysis-heading" className="mt-2 break-words text-2xl font-semibold tracking-tight text-heading sm:text-3xl">{analysis.job_title?.trim() || 'Untitled role'}</h1><p className="mt-2 text-sm text-secondary">Original saved results · scoring version {analysis.scoring_version}</p></div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" icon={<Download aria-hidden="true" className="size-4" />} onClick={() => setExportForKey(requestKey)}>Download PDF</Button>
          <Link to="/analyze" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control border border-border bg-white px-3.5 text-sm font-medium text-heading hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"><FilePlus2 aria-hidden="true" className="size-4" />New analysis</Link>
        </div>
      </header>

      <Alert variant="information" title="This is a saved snapshot">Scores and skill results remain as originally saved. Guidance and interview questions are generated from these trusted results; your resume file, extracted text and original job description are not retained.</Alert>
      <label className="flex items-start gap-3 rounded-control border border-border bg-white p-4 text-sm text-heading"><input type="checkbox" checked={externalAiConsent} onChange={(event) => setExternalAiConsent(event.currentTarget.checked)} className="mt-0.5 size-4 accent-indigo-700"/><span>Allow Groq to process minimized career data if Groq is configured.<span className="mt-1 block text-xs leading-5 text-secondary">Role category, match scores and skill classifications may be sent. Resume text, job description, written answers and personal account details are excluded. This choice applies to generation actions on this page only.</span></span></label>

      <div className="grid gap-4 lg:grid-cols-[minmax(220px,0.38fr)_minmax(0,0.62fr)]">
        <Card><CardContent className="grid justify-items-center gap-3 pt-5 sm:pt-6"><div className="flex items-center gap-1"><h2 className="text-sm font-semibold text-heading">Estimated match</h2><MetricInfo label="overall estimated match">This is the score saved with this report. It is not recalculated when the report is opened.</MetricInfo></div><MatchScoreChart score={analysis.overall_score} /><p className="text-center text-xs leading-5 text-secondary">{analysis.score_status.replaceAll('_', ' ')} · scoring version {analysis.scoring_version}</p></CardContent></Card>
        <MatchBreakdown result={analysis} />
      </div>
      <ScoreInsights result={analysis} />
      <SkillSummary result={analysis} />
      <SkillComparison result={analysis} />
      <SavedSkillGaps analysis={analysis} />
      <SkillGapCategoryCoverage result={analysis} />
      {guidanceError && <Alert variant="error" title="Saved preparation needs attention">{guidanceError}</Alert>}
      <section className="grid gap-4" aria-label="Saved recommendations">
        <Card><CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-base font-semibold text-heading">Career recommendations</h2><p className="mt-1 text-sm text-secondary">Generated from this saved report. Each regeneration is stored as a separate version.</p></div><div className="flex gap-2">{guidanceBusy && <Button variant="outline" onClick={cancelGeneration}>Cancel</Button>}<Button loading={guidanceBusy} disabled={!guidanceLoaded} onClick={() => void createRecommendations()}>{recommendations.length ? 'Regenerate guidance' : 'Generate guidance'}</Button></div></div></CardHeader>
          {copyMessage && <p role="status" className="px-5 text-sm text-secondary">{copyMessage}</p>}
          {!guidanceLoaded ? <CardContent><p role="status" className="text-sm text-secondary">Loading saved recommendation versions…</p></CardContent> : recommendations.length === 0 ? <CardContent><p className="text-sm text-secondary">No saved recommendations yet.</p></CardContent> : <CardContent className="grid gap-4">{recommendations.map((item, index) => <article key={item.id} className="grid gap-3 border-t border-border pt-4 first:border-0 first:pt-0"><div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><Badge variant={item.source === 'ollama' ? 'success' : 'warning'}>{item.source === 'groq' ? 'Groq' : item.source === 'ollama' ? 'Ollama' : 'Rule-based fallback'}</Badge><span className="text-xs text-secondary">Version {recommendations.length - index} · {dateLabel(item.created_at)}</span></div><div className="flex gap-1"><Button variant="outline" size="small" disabled={guidanceBusy} onClick={() => void copyRecommendation(item)}>Copy</Button><Button variant="ghost" size="small" disabled={guidanceBusy} aria-label="Delete recommendation version" onClick={() => void removeRecommendation(item)} icon={<Trash2 aria-hidden="true" className="size-4"/>}>Delete</Button></div></div><p className="text-sm leading-6 text-secondary">{item.recommendations.career_assessment}</p><div className="grid gap-3 sm:grid-cols-2"><div><h3 className="text-sm font-medium text-heading">Resume improvements</h3><ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-secondary">{item.recommendations.resume_improvements.map((entry, i) => <li key={`${i}-${entry.suggestion}`}>{entry.suggestion}</li>)}</ul></div><div><h3 className="text-sm font-medium text-heading">Learning priorities</h3><ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-secondary">{item.recommendations.learning_roadmap.map((entry) => <li key={entry.skill}>{entry.skill} ({entry.requirement_type}): {entry.action}</li>)}</ul></div></div>{item.recommendations.project_ideas.length > 0 && <div><h3 className="text-sm font-medium text-heading">Project ideas</h3><ul className="mt-1 list-disc pl-5 text-sm text-secondary">{item.recommendations.project_ideas.map((entry) => <li key={entry.title}>{entry.title}: {entry.description}</li>)}</ul></div>}{item.warnings.map((warning, i) => <p key={`${i}-${warning}`} className="text-xs text-secondary">{warning}</p>)}</article>)}</CardContent>}
        </Card>
      </section>
      <section className="grid gap-4" aria-label="Interview practice sessions">
        <Card><CardHeader><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-base font-semibold text-heading">Interview practice</h2><p className="mt-1 text-sm text-secondary">Questions and written answers are saved to this account.</p></div><MessageSquareText aria-hidden="true" className="size-5 text-secondary"/></div></CardHeader><CardContent className="grid gap-4"><div className="flex flex-wrap items-end gap-3"><label className="grid gap-1 text-xs font-medium text-secondary">Difficulty<select className="min-h-10 rounded-control border border-border bg-white px-3 text-sm text-heading" value={difficulty} onChange={(event) => setDifficulty(event.target.value as typeof difficulty)}><option value="beginner">Beginner</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></label><label className="grid gap-1 text-xs font-medium text-secondary">Questions<select className="min-h-10 rounded-control border border-border bg-white px-3 text-sm text-heading" value={questionCount} onChange={(event) => setQuestionCount(Number(event.target.value))}>{[1,2,3,4,5].map((count) => <option key={count} value={count}>{count}</option>)}</select></label><label className="flex min-h-10 items-center gap-2 text-sm text-secondary"><input type="checkbox" checked={includeAnswers} onChange={(event) => setIncludeAnswers(event.currentTarget.checked)}/>Include sample answers</label>{guidanceBusy && <Button variant="outline" onClick={cancelGeneration}>Cancel</Button>}<Button loading={guidanceBusy} disabled={!guidanceLoaded} onClick={() => void createInterview()}>Start new practice</Button></div>
          {!guidanceLoaded ? <p role="status" className="text-sm text-secondary">Loading interview sessions…</p> : sessions.length === 0 ? <p className="text-sm text-secondary">No interview sessions yet.</p> : <ul className="grid gap-2">{sessions.map((session) => <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border p-3"><div><p className="text-sm font-medium text-heading">{session.difficulty[0].toUpperCase() + session.difficulty.slice(1)} · {session.generated_question_count} questions</p><p className="mt-1 text-xs text-secondary">{session.status.replaceAll('_', ' ')} · {dateLabel(session.created_at)} · {session.source === 'groq' ? 'Groq' : session.source === 'ollama' ? 'Ollama' : 'rule-based fallback'}</p></div><div className="flex gap-2"><Link to={`/interview-sessions/${session.id}`} className="inline-flex min-h-9 items-center rounded-control border border-border px-3 text-sm font-medium text-heading hover:bg-subtle">{session.status === 'completed' ? 'Review summary' : 'Continue practicing'}</Link><Button size="small" variant="ghost" disabled={guidanceBusy} aria-label="Delete interview session" onClick={() => void removeInterview(session)} icon={<Trash2 aria-hidden="true" className="size-4"/>}>Delete</Button></div></li>)}</ul>}
          <p className="text-xs leading-5 text-secondary">Saved guidance and written answers remain stored until you delete them or delete this analysis.</p>
        </CardContent></Card>
      </section>
      {analysis.warnings.length > 0 && <Card><CardHeader><h2 className="text-base font-semibold text-heading">Analysis notes</h2></CardHeader><CardContent><ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-secondary">{analysis.warnings.map((warning, index) => <li key={`${index}-${warning}`}>{warning}</li>)}</ul></CardContent></Card>}
      <p className="text-xs leading-5 text-secondary">{analysis.disclaimer}</p>
      <p className="text-xs leading-5 text-muted">Snapshot version {analysis.snapshot_version}. This report is rendered from stored, validated data without running matching or AI services.</p>
      {exportOpen && <PdfExportDialog
        result={analysis}
        analysisCreatedAt={analysis.created_at}
        recommendationOptions={recommendationOptions}
        onClose={() => setExportForKey(null)}
      />}
    </section>
  )
}

function SavedSkillGaps({ analysis }: { analysis: SavedAnalysis }) {
  const groups = [
    { title: 'Higher-priority gaps', items: analysis.skill_gap_analysis.high_priority },
    { title: 'Medium-priority gaps', items: analysis.skill_gap_analysis.medium_priority },
    { title: 'Other review items', items: analysis.skill_gap_analysis.review_priority },
  ].filter((group) => group.items.length > 0)
  const learningOrder = analysis.skill_gap_analysis.suggested_learning_order

  return <Card><CardHeader><h2 className="text-base font-semibold text-heading">Saved skill gap details</h2><p className="text-sm text-secondary">These are the gap notes stored with the original report.</p></CardHeader><CardContent className="grid gap-5">
    {groups.length === 0 && <p className="text-sm text-secondary">No prioritized gap items were included in this saved snapshot.</p>}
    {groups.map((group) => <section key={group.title}><h3 className="text-sm font-semibold text-heading">{group.title}</h3><ul className="mt-2 grid gap-2 sm:grid-cols-2">{group.items.map((item, index) => <li key={`${item.skill}-${index}`} className="min-w-0 rounded-control border border-border p-3"><p className="break-words text-sm font-medium text-heading">{item.skill}</p><p className="mt-1 text-xs text-secondary">{item.requirement_type} · {item.priority}</p>{item.reason && <p className="mt-2 break-words text-xs leading-5 text-secondary">{item.reason}</p>}</li>)}</ul></section>)}
    {learningOrder.length > 0 && <section><h3 className="text-sm font-semibold text-heading">Suggested learning order</h3><ol className="mt-2 flex flex-wrap gap-2">{learningOrder.map((skill, index) => <li key={`${skill}-${index}`} className="rounded-full border border-border bg-subtle/50 px-3 py-1.5 text-xs text-secondary">{index + 1}. {skill}</li>)}</ol></section>}
  </CardContent></Card>
}

