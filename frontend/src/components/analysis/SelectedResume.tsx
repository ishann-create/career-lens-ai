import { FileText, RefreshCw, Trash2 } from 'lucide-react'
import { Badge, Button } from '../ui'
import { formatFileSize, getResumeTypeLabel } from '../../lib/analysisValidation'

interface SelectedResumeProps {
  file: File
  onReplace: () => void
  onRemove: () => void
  disabled?: boolean
}

export function SelectedResume({ file, onReplace, onRemove, disabled = false }: SelectedResumeProps) {
  return (
    <div className="flex min-w-0 flex-col gap-4 rounded-panel border border-border bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-control bg-subtle text-secondary">
          <FileText aria-hidden="true" className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-heading" title={file.name}>{file.name}</p>
          <p className="mt-1 text-xs text-secondary">{getResumeTypeLabel(file)} · {formatFileSize(file.size)}</p>
        </div>
        <Badge variant="success" className="shrink-0">Selected</Badge>
      </div>
      <div className="flex shrink-0 gap-2 sm:pl-2">
        <Button disabled={disabled} size="small" variant="outline" icon={<RefreshCw aria-hidden="true" className="size-3.5" />} onClick={onReplace} aria-label="Replace resume file">Replace</Button>
        <Button disabled={disabled} size="small" variant="ghost" icon={<Trash2 aria-hidden="true" className="size-3.5" />} onClick={onRemove} aria-label="Remove resume file">Remove</Button>
      </div>
    </div>
  )
}
