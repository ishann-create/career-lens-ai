import { useId } from 'react'
import { ArrowLeft, ArrowRight, CheckCircle2 } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, ProgressBar } from '../ui'
import type { InterviewResponse } from '../../types/interviews'

function categoryLabel(category: string): string {
  const labels: Record<string, string> = {
    technical: 'Technical',
    practical: 'Practical',
    skill_gap: 'Skill gap',
    scenario_based: 'Scenario based',
    behavioral: 'Behavioral',
  }
  return labels[category] ?? `Other category · ${category.replaceAll('_', ' ')}`
}

function skillStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    matched: 'Detected in resume',
    missing_required: 'Not detected · required',
    missing_preferred: 'Not detected · preferred',
    unclassified: 'Unclassified',
    general: 'General role topic',
  }
  return labels[status] ?? `Other status · ${status.replaceAll('_', ' ')}`
}

export function InterviewPractice({
  response,
  currentIndex,
  answers,
  practicedIds,
  revealedHintIds,
  revealedSampleAnswerIds,
  viewedCount,
  includeAnswers,
  busy,
  onIndexChange,
  onAnswerChange,
  onPracticedChange,
  onHintToggle,
  onSampleAnswerToggle,
  onSummary,
  onRegenerate,
}: {
  response: InterviewResponse
  currentIndex: number
  answers: Record<number, string>
  practicedIds: number[]
  revealedHintIds: number[]
  revealedSampleAnswerIds: number[]
  viewedCount: number
  includeAnswers: boolean
  busy: boolean
  onIndexChange: (index: number) => void
  onAnswerChange: (questionId: number, answer: string) => void
  onPracticedChange: (questionId: number, practiced: boolean) => void
  onHintToggle: (questionId: number) => void
  onSampleAnswerToggle: (questionId: number) => void
  onSummary: () => void
  onRegenerate: () => void
}) {
  const question = response.questions[currentIndex]
  const questionCount = response.questions.length
  const practicedCount = response.questions.filter((item) => practicedIds.includes(item.id)).length
  const isPracticed = practicedIds.includes(question.id)
  const hintVisible = revealedHintIds.includes(question.id)
  const answerVisible = revealedSampleAnswerIds.includes(question.id)
  const answerHelpId = useId()
  const answerCountId = useId()
  const hintId = useId()
  const sampleAnswerId = useId()
  const lastQuestion = currentIndex === questionCount - 1

  return (
    <div className="grid min-w-0 gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={response.available && response.source !== 'rule_based_fallback' ? 'success' : 'warning'}>
            {response.source === 'groq' ? 'Groq-generated questions' : response.source === 'ollama' ? 'Ollama-generated questions' : 'Rule-based practice questions'}
          </Badge>
          <Badge variant="neutral">{response.difficulty[0].toUpperCase() + response.difficulty.slice(1)}</Badge>
          <span className="text-xs tabular-nums text-secondary">Question {currentIndex + 1} of {questionCount}</span>
        </div>
        <Button variant="outline" disabled={busy} onClick={onRegenerate}>Generate a new set</Button>
      </div>

      {response.source === 'rule_based_fallback' && (
        <div className="rounded-control border border-amber-200 bg-warning-background px-4 py-3 text-sm leading-6 text-warning">
          AI generation was unavailable, not selected, or declined. These are deterministic practice questions.
        </div>
      )}
      {response.warnings.length > 0 && (
        <div className="grid gap-2">
          {response.warnings.map((warning, index) => <p key={`${index}-${warning}`} className="rounded-control border border-border bg-white px-4 py-3 text-sm leading-6 text-secondary">{warning}</p>)}
        </div>
      )}
      {includeAnswers && response.questions.some((item) => !item.sample_answer?.trim()) && (
        <p className="text-xs leading-5 text-secondary">Some sample answers were omitted after validation. The associated questions are still available to practice.</p>
      )}

      <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,1fr)_260px]">
        <Card className="min-w-0">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs font-medium uppercase tracking-wide text-muted">{categoryLabel(question.category)}</p>
                <h2 className="mt-2 break-words text-xl font-semibold leading-8 tracking-tight text-heading sm:text-2xl">{question.question}</h2>
              </div>
              {question.skill && <Badge variant="neutral">{question.skill}</Badge>}
            </div>
            {question.skill && <p className="mt-3 text-xs text-secondary">Skill status: {skillStatusLabel(question.skill_status)}</p>}
          </CardHeader>
          <CardContent className="grid gap-5">
            {(question.hint.trim() || (includeAnswers && question.sample_answer?.trim())) && (
              <div className="grid gap-3 border-t border-border pt-4">
                {question.hint.trim() && (
                  <div>
                    <button type="button" aria-expanded={hintVisible} aria-controls={hintId} disabled={busy} onClick={() => onHintToggle(question.id)} className="min-h-10 rounded-control border border-border bg-subtle px-4 text-sm font-medium text-accent hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                      {hintVisible ? 'Hide hint' : 'Show hint'}
                    </button>
                    {hintVisible && <p id={hintId} className="mt-1 break-words rounded-control bg-subtle/60 px-3.5 py-3 text-sm leading-6 text-secondary">{question.hint}</p>}
                  </div>
                )}
                {includeAnswers && question.sample_answer?.trim() && (
                  <div>
                    <button type="button" aria-expanded={answerVisible} aria-controls={sampleAnswerId} disabled={busy} onClick={() => onSampleAnswerToggle(question.id)} className="min-h-10 rounded-control border border-border bg-subtle px-4 text-sm font-medium text-accent hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
                      {answerVisible ? 'Hide sample answer' : 'Show sample answer'}
                    </button>
                    {answerVisible && (
                      <div id={sampleAnswerId} className="mt-1 rounded-control border border-border bg-subtle/40 p-3.5">
                        <pre className="max-h-80 overflow-x-auto whitespace-pre-wrap break-words font-sans text-sm leading-6 text-secondary">{question.sample_answer}</pre>
                        <p className="mt-3 text-xs leading-5 text-muted">{response.source !== 'rule_based_fallback' ? 'AI-generated sample answers may contain mistakes. Review them before relying on them.' : 'These deterministic sample answers are examples. Adapt them to your own understanding.'}</p>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {(!includeAnswers || !question.sample_answer?.trim()) && (
              <p className="text-sm text-secondary">{includeAnswers
                ? 'No sample answer was returned for this question. Try the hint or generate a new set.'
                : 'To see examples, start a new interview with “Include sample answers” selected.'}</p>
            )}
            <div className="grid gap-2">
              <label htmlFor={`interview-answer-${question.id}`} className="text-sm font-medium text-heading">Your answer</label>
              <textarea
                id={`interview-answer-${question.id}`}
                value={answers[question.id] ?? ''}
                onChange={(event) => onAnswerChange(question.id, event.currentTarget.value)}
                disabled={busy}
                placeholder="Write your answer here, or practice speaking aloud."
                rows={6}
                aria-describedby={`${answerHelpId} ${answerCountId}`}
                className="min-h-36 w-full resize-y rounded-control border border-border bg-white px-3.5 py-3 text-sm leading-6 text-heading placeholder:text-muted focus-visible:border-accent focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-900/10 disabled:bg-subtle/50"
              />
              <p id={answerHelpId} className="text-xs leading-5 text-secondary">Optional. Your answer remains in memory for this session and is not sent to the backend.</p>
              <p id={answerCountId} className="text-right text-xs tabular-nums text-muted">{(answers[question.id] ?? '').length.toLocaleString()} characters</p>
            </div>

            <label className="flex min-h-11 cursor-pointer items-center gap-3 border-t border-border pt-4 text-sm font-medium text-heading">
              <input type="checkbox" checked={isPracticed} disabled={busy} onChange={(event) => onPracticedChange(question.id, event.currentTarget.checked)} className="size-4 rounded border-border accent-emerald-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" />
              Mark this question as practiced
            </label>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
              <Button variant="outline" disabled={busy || currentIndex === 0} onClick={() => onIndexChange(currentIndex - 1)} icon={<ArrowLeft aria-hidden="true" className="size-4" />}>Previous</Button>
              {lastQuestion ? (
                <Button disabled={busy} onClick={onSummary} trailingIcon={<CheckCircle2 aria-hidden="true" className="size-4" />}>Finish practice</Button>
              ) : (
                <Button disabled={busy} onClick={() => onIndexChange(currentIndex + 1)} trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />}>Next question</Button>
              )}
              <Button variant="ghost" disabled={busy} onClick={onSummary}>View summary</Button>
            </div>
          </CardContent>
        </Card>

        <aside className="grid content-start gap-4">
          <Card>
            <CardHeader>
              <h2 className="text-sm font-semibold text-heading">Session navigation</h2>
              <p className="mt-1 text-xs leading-5 text-secondary">Viewing a question does not mark it as practiced.</p>
            </CardHeader>
            <CardContent className="grid gap-4">
              <nav aria-label="Interview question navigation" className="grid grid-cols-5 gap-2">
                {response.questions.map((item, index) => {
                  const active = index === currentIndex
                  const practiced = practicedIds.includes(item.id)
                  return <button key={item.id} type="button" aria-label={`Go to question ${index + 1}${practiced ? ', practiced' : ''}`} aria-current={active ? 'step' : undefined} disabled={busy} onClick={() => onIndexChange(index)} className={`relative flex size-10 items-center justify-center rounded-control border text-sm font-medium tabular-nums focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:opacity-60 ${active ? 'border-heading bg-heading text-white' : 'border-border bg-white text-secondary hover:bg-subtle'}`}>
                    {index + 1}{practiced && <span aria-hidden="true" className="absolute -right-1 -top-1 size-2 rounded-full bg-accent" />}
                  </button>
                })}
              </nav>
              <ProgressBar value={questionCount ? (practicedCount / questionCount) * 100 : 0} label={`Practice progress · ${practicedCount} of ${questionCount} practiced`} color="success" showPercentage />
              <p className="text-xs leading-5 text-secondary">{viewedCount} unique {viewedCount === 1 ? 'hint' : 'hints'} viewed in this session.</p>
            </CardContent>
          </Card>
        </aside>
      </div>
    </div>
  )
}
