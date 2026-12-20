import { ArrowRight } from 'lucide-react'
import { Button, Card, CardContent, CardHeader } from '../ui'
import type { InterviewDifficulty } from '../../types/interviews'

const difficulties: { value: InterviewDifficulty; label: string; description: string }[] = [
  { value: 'beginner', label: 'Beginner', description: 'Core concepts and fundamental knowledge.' },
  { value: 'intermediate', label: 'Intermediate', description: 'Practical implementation and problem solving.' },
  { value: 'advanced', label: 'Advanced', description: 'Design decisions, trade-offs and deeper reasoning.' },
]

export function InterviewSetup({
  difficulty,
  questionCount,
  includeAnswers,
  busy,
  canGenerate,
  onDifficultyChange,
  onQuestionCountChange,
  onIncludeAnswersChange,
  onGenerate,
}: {
  difficulty: InterviewDifficulty
  questionCount: number
  includeAnswers: boolean
  busy: boolean
  canGenerate: boolean
  onDifficultyChange: (difficulty: InterviewDifficulty) => void
  onQuestionCountChange: (count: number) => void
  onIncludeAnswersChange: (include: boolean) => void
  onGenerate: () => void
}) {
  return (
    <Card>
      <CardHeader>
        <h2 className="text-base font-semibold text-heading">Set up a practice session</h2>
        <p className="mt-1 text-sm leading-6 text-secondary">Choose a level and length. Questions are generated only after you start.</p>
      </CardHeader>
      <CardContent>
        <div className="grid gap-6">
          <fieldset className="grid gap-3" disabled={busy}>
            <legend className="text-sm font-medium text-heading">Difficulty</legend>
            <div className="grid gap-2 md:grid-cols-3">
              {difficulties.map((item) => {
                const selected = difficulty === item.value
                return (
                  <label key={item.value} className={`flex min-h-[82px] cursor-pointer flex-col justify-center rounded-control border px-3.5 py-3 transition-colors focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent ${selected ? 'border-heading bg-subtle/70' : 'border-border bg-white hover:bg-subtle/50'}`}>
                    <span className="flex items-center gap-2 text-sm font-medium text-heading">
                      <input type="radio" name="interview-difficulty" value={item.value} checked={selected} onChange={() => onDifficultyChange(item.value)} className="size-4 accent-emerald-800" />
                      {item.label}
                    </span>
                    <span className="mt-1 pl-6 text-xs leading-5 text-secondary">{item.description}</span>
                  </label>
                )
              })}
            </div>
          </fieldset>

          <fieldset className="grid gap-3" disabled={busy}>
            <legend className="text-sm font-medium text-heading">Number of questions</legend>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Number of interview questions">
              {[1, 2, 3, 4, 5].map((count) => (
                <label key={count} className={`flex size-11 cursor-pointer items-center justify-center rounded-control border text-sm font-medium focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent ${questionCount === count ? 'border-heading bg-heading text-white' : 'border-border bg-white text-secondary hover:bg-subtle'}`}>
                  <input type="radio" name="interview-question-count" value={count} checked={questionCount === count} onChange={() => onQuestionCountChange(count)} className="sr-only" />
                  {count}
                </label>
              ))}
            </div>
            <p className="text-xs text-muted">Select 1 to 5. Three questions is a shorter starting session.</p>
          </fieldset>

          <label className="flex min-h-11 cursor-pointer items-start gap-3 border-t border-border pt-4 text-sm text-heading">
            <input type="checkbox" checked={includeAnswers} disabled={busy} onChange={(event) => onIncludeAnswersChange(event.currentTarget.checked)} className="mt-0.5 size-4 rounded border-border accent-emerald-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" />
            <span>
              Include sample answers
              <span className="mt-1 block text-xs leading-5 text-secondary">Answers stay hidden until you choose to reveal them. The backend may omit an answer that does not pass validation.</span>
            </span>
          </label>


          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
            <p className="max-w-lg text-xs leading-5 text-secondary">Your practice answers stay in this browser session and are not sent to the backend.</p>
            <Button disabled={!canGenerate || busy} onClick={onGenerate} trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />}>
              Generate interview questions
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
