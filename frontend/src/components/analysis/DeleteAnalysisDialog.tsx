import { useEffect, useRef } from 'react'
import { Button } from '../ui/Button'

interface DeleteAnalysisDialogProps {
  jobTitle: string
  pending: boolean
  error: string | null
  onCancel: () => void
  onConfirm: () => void
}

export function DeleteAnalysisDialog({ jobTitle, pending, error, onCancel, onConfirm }: DeleteAnalysisDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    dialog.showModal()
    cancelRef.current?.focus()
    return () => {
      if (dialog.open) dialog.close()
    }
  }, [])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="delete-analysis-title"
      aria-describedby="delete-analysis-description"
      onCancel={(event) => { event.preventDefault(); if (!pending) onCancel() }}
      className="m-auto w-[min(100%-2rem,32rem)] rounded-panel border border-border bg-white p-0 text-heading shadow-popover backdrop:bg-zinc-950/35"
    >
      <div className="grid gap-5 p-5 sm:p-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-error">Permanent action</p>
          <h2 id="delete-analysis-title" className="mt-2 text-lg font-semibold">Delete this saved analysis?</h2>
          <p id="delete-analysis-description" className="mt-2 break-words text-sm font-medium text-heading">{jobTitle}</p>
        </div>
        <p className="text-sm leading-6 text-secondary">
          This permanently deletes the report, its saved recommendations, interview sessions, questions and answers, and skill reviews. Resume metadata is retained. Your account and other reports are not deleted.
        </p>
        {error && <p role="alert" className="rounded-control border border-error/20 bg-error-background px-3 py-2 text-sm text-error">{error}</p>}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button ref={cancelRef} variant="outline" disabled={pending} onClick={onCancel}>Cancel</Button>
          <Button variant="danger" loading={pending} disabled={pending} onClick={onConfirm}>Delete analysis</Button>
        </div>
      </div>
    </dialog>
  )
}
