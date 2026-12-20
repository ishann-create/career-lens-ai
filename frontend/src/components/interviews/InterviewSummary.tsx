import { ArrowLeft, ArrowRight, RotateCcw } from 'lucide-react'
import { Alert, Badge, Button, Card, CardContent, CardHeader, ProgressBar } from '../ui'
import type { InterviewResponse } from '../../types/interviews'

export function InterviewSummary({
  response,
  answers,
  practicedIds,
  viewedHintIds,
  viewedSampleAnswerIds,
  busy,
  onReview,
  onContinue,
  onRegenerate,
  onStartNew,
}: {
  response: InterviewResponse
  answers: Record<number, string>
  practicedIds: number[]
  viewedHintIds: number[]
  viewedSampleAnswerIds: number[]
  busy: boolean
  onReview: () => void
  onContinue: () => void
  onRegenerate: () => void
  onStartNew: () => void
}) {
  const questions = response.questions
  const questionIds = new Set(questions.map((question) => question.id))
  const practiced = questions.filter((question) => practicedIds.includes(question.id)).length
  const remaining = questions.length - practiced
  const writtenAnswers = questions.filter((question) => (answers[question.id] ?? '').trim().length > 0).length
  const hintsViewed = viewedHintIds.filter((id) => questionIds.has(id)).length
  const sampleAnswersViewed = viewedSampleAnswerIds.filter((id) => questionIds.has(id)).length
  const jobTitle = response.job_title?.trim() || 'Unspecified role'

  return (
    <div className="grid min-w-0 gap-5">
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-4">
        <Badge variant={response.available && response.source !== 'rule_based_fallback' ? 'success' : 'warning'}>
          {response.source === 'groq' ? 'Groq-generated questions' : response.source === 'ollama' ? 'Ollama-generated questions' : 'Rule-based practice questions'}
        </Badge>
        <span className="text-xs text-secondary">Session summary · {jobTitle}</span>
      </div>
      {response.source === 'rule_based_fallback' && (
        <Alert variant="warning" title="AI generation was unavailable or could not be validated">
          These deterministic practice questions are shown as a fallback. Review them as general practice prompts.
        </Alert>
      )}
      {response.warnings.length > 0 && (
        <div className="grid gap-2">
          {response.warnings.map((warning, index) => <Alert key={`${index}-${warning}`} variant="information" title="Practice note">{warning}</Alert>)}
        </div>
      )}

      <Card>
        <CardHeader>
          <h2 className="text-base font-semibold text-heading">Practice session summary</h2>
          <p className="mt-1 text-sm leading-6 text-secondary">A record of what you reviewed in this session, not an assessment of interview performance.</p>
        </CardHeader>
        <CardContent className="grid gap-5">
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            <SummaryValue label="Target role" value={jobTitle} />
            <SummaryValue label="Difficulty" value={response.difficulty[0].toUpperCase() + response.difficulty.slice(1)} />
            <SummaryValue label="Questions" value={questions.length.toString()} />
            <SummaryValue label="Practiced" value={practiced.toString()} />
            <SummaryValue label="Remaining" value={remaining.toString()} />
            <SummaryValue label="Written answers" value={writtenAnswers.toString()} />
            <SummaryValue label="Hints viewed" value={hintsViewed.toString()} />
            <SummaryValue label="Sample answers viewed" value={sampleAnswersViewed.toString()} />
          </dl>
          <ProgressBar value={questions.length ? (practiced / questions.length) * 100 : 0} label={`Practice progress · ${practiced} of ${questions.length} marked practiced`} color="success" showPercentage />
          {remaining === 0 && <p role="status" className="text-sm text-success">All questions are marked as practiced. This does not indicate proficiency.</p>}
          <div className="flex flex-wrap gap-2 border-t border-border pt-4">
            <Button variant="outline" onClick={onReview} disabled={busy} icon={<ArrowLeft aria-hidden="true" className="size-4" />}>Review questions</Button>
            {remaining > 0 && <Button onClick={onContinue} disabled={busy} trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />}>Continue practicing</Button>}
            <Button variant="secondary" onClick={onRegenerate} disabled={busy} icon={<RotateCcw aria-hidden="true" className="size-4" />}>Generate another set</Button>
            <Button variant="ghost" onClick={onStartNew} disabled={busy}>Start new session</Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <h2 className="text-base font-semibold text-heading">Review your answers</h2>
          <p className="mt-1 text-sm text-secondary">Typed answers are only available in this in-memory session.</p>
        </CardHeader>
        <CardContent>
          <ol className="grid gap-2">
            {questions.map((question, index) => (
              <li key={question.id}>
                <details className="group rounded-control border border-border bg-white open:bg-subtle/30">
                  <summary className="cursor-pointer list-none rounded-control px-3.5 py-3 text-sm font-medium text-heading marker:hidden focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                    <span className="mr-2 text-muted">{index + 1}.</span>{question.question}
                  </summary>
                  <div className="border-t border-border px-3.5 py-3">
                    {(answers[question.id] ?? '').trim() ? (
                      <p className="whitespace-pre-wrap break-words text-sm leading-6 text-secondary">{answers[question.id]}</p>
                    ) : (
                      <p className="text-sm text-muted">No typed answer saved. Speaking practice does not require a written answer.</p>
                    )}
                  </div>
                </details>
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
    </div>
  )
}

function SummaryValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 rounded-control border border-border px-3 py-3">
      <dt className="text-xs leading-5 text-secondary">{label}</dt>
      <dd className="mt-1 break-words text-base font-semibold tabular-nums text-heading">{value}</dd>
    </div>
  )
}
