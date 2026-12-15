import { useRef, useState, type ChangeEvent, type DragEvent, type RefObject } from 'react'
import { Upload } from 'lucide-react'
import { RESUME_FILE_INPUT_ACCEPT, MAX_RESUME_SIZE_LABEL } from '../../constants/analysis'
import { cn } from '../../lib/utils'
import { SelectedResume } from './SelectedResume'

interface ResumeDropzoneProps {
  file: File | null
  error?: string
  inputRef: RefObject<HTMLInputElement | null>
  onFilesSelected: (files: File[]) => void
  onRemove: () => void
  disabled?: boolean
}

export function ResumeDropzone({ file, error, inputRef, onFilesSelected, onRemove, disabled = false }: ResumeDropzoneProps) {
  const [dragging, setDragging] = useState(false)
  const dropzoneRef = useRef<HTMLLabelElement>(null)

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    onFilesSelected(Array.from(event.currentTarget.files ?? []))
    // Clearing the native value allows selecting this same file again later.
    event.currentTarget.value = ''
  }

  function handleDragOver(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault()
    event.stopPropagation()
    setDragging(true)
  }

  function handleDragLeave(event: DragEvent<HTMLLabelElement>) {
    if (dropzoneRef.current?.contains(event.relatedTarget as Node | null)) return
    setDragging(false)
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault()
    event.stopPropagation()
    setDragging(false)
    onFilesSelected(Array.from(event.dataTransfer.files))
  }

  return (
    <div className="grid gap-3">
      <input
        ref={inputRef}
        id="resume-file-input"
        type="file"
        accept={RESUME_FILE_INPUT_ACCEPT}
        disabled={disabled}
        onChange={handleChange}
        aria-label="Choose a PDF or DOCX resume"
        aria-invalid={Boolean(error)}
        aria-describedby={error ? 'resume-file-error' : 'resume-file-help'}
        className="sr-only"
      />
      {file ? (
        <>
          <span id="resume-file-help" className="sr-only">PDF or DOCX file, maximum {MAX_RESUME_SIZE_LABEL}.</span>
          <SelectedResume file={file} onReplace={() => inputRef.current?.click()} onRemove={onRemove} disabled={disabled} />
        </>
      ) : (
        <label
          ref={dropzoneRef}
          htmlFor="resume-file-input"
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={cn(
            'flex min-h-40 cursor-pointer flex-col items-center justify-center rounded-panel border border-dashed px-4 py-7 text-center transition-colors duration-ui hover:border-zinc-400 hover:bg-subtle/50 focus-within:border-accent focus-within:ring-4 focus-within:ring-emerald-900/10',
            dragging && 'border-accent bg-accent-background',
            error && 'border-error bg-error-background/30',
            disabled && 'cursor-not-allowed opacity-60',
          )}
        >
          <span className="mb-3 flex size-10 items-center justify-center rounded-full bg-subtle text-secondary">
            <Upload aria-hidden="true" className="size-5" />
          </span>
          <span className="text-sm font-medium text-heading">Drop your resume here</span>
          <span className="mt-1 text-sm text-secondary">or <span className="font-medium text-heading underline underline-offset-2">browse files</span></span>
          <span id="resume-file-help" className="mt-3 text-xs text-muted">PDF or DOCX · Maximum {MAX_RESUME_SIZE_LABEL}</span>
        </label>
      )}
      {error && <p id="resume-file-error" role="alert" className="text-sm text-error">{error}</p>}
    </div>
  )
}
