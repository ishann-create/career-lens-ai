import { useId, useState, type ChangeEvent, type TextareaHTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

export interface TextareaProps extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, 'id'> {
  label: string
  id?: string
  error?: string
  helperText?: string
  showCharacterCount?: boolean
}

export function Textarea({
  label, id, error, helperText, showCharacterCount = false, maxLength, value, defaultValue,
  onChange, className, ...props
}: TextareaProps) {
  const generatedId = useId()
  const textareaId = id ?? generatedId
  const descriptionId = `${textareaId}-description`
  const message = error ?? helperText
  const [uncontrolledLength, setUncontrolledLength] = useState(String(defaultValue ?? '').length)
  const currentLength = value === undefined ? uncontrolledLength : String(value).length

  function handleChange(event: ChangeEvent<HTMLTextAreaElement>) {
    if (value === undefined) setUncontrolledLength(event.target.value.length)
    onChange?.(event)
  }

  return (
    <div className="grid gap-1.5">
      <label htmlFor={textareaId} className="text-sm font-medium text-heading">{label}</label>
      <textarea
        {...props}
        id={textareaId}
        {...(value === undefined ? { defaultValue } : { value })}
        onChange={handleChange}
        maxLength={maxLength}
        aria-invalid={Boolean(error)}
        aria-describedby={message || showCharacterCount ? descriptionId : undefined}
        className={cn(
          'min-h-28 w-full resize-y rounded-control border border-border bg-white px-3.5 py-3 text-sm leading-6 text-heading placeholder:text-muted transition-colors duration-ui focus-visible:border-accent focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-900/10 disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted',
          error && 'border-error focus-visible:border-error focus-visible:ring-red-900/10',
          className,
        )}
      />
      {(message || showCharacterCount) && (
        <div id={descriptionId} className="flex items-start justify-between gap-3 text-xs leading-5">
          <span className={error ? 'text-error' : 'text-secondary'}>{message}</span>
          {showCharacterCount && (
            <span className="shrink-0 text-secondary" aria-live="polite">
              {currentLength}{maxLength ? ` / ${maxLength}` : ''} characters
            </span>
          )}
        </div>
      )}
    </div>
  )
}
