import { Button, Spinner } from '../ui'

export function InterviewLoading({ onCancel }: { onCancel: () => void }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-control border border-border bg-white px-4 py-4" aria-busy="true">
      <div className="flex items-start gap-3">
        <Spinner label="Preparing interview questions" />
        <div role="status" aria-live="polite">
          <p className="text-sm font-medium text-heading">Preparing your interview questions…</p>
          <p className="mt-1 text-xs leading-5 text-secondary">Your local AI model is generating questions for your selected role and difficulty.</p>
        </div>
      </div>
      <Button variant="outline" onClick={onCancel}>Cancel request</Button>
    </div>
  )
}
