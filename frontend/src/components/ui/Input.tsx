import { useId, type InputHTMLAttributes, type ReactNode } from 'react'
import { cn } from '../../lib/utils'

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  label: ReactNode
  id?: string
  error?: string
  helperText?: string
}

export function Input({ label, id, error, helperText, className, ...props }: InputProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const descriptionId = `${inputId}-description`
  const message = error ?? helperText

  return (
    <div className="grid gap-1.5">
      <label htmlFor={inputId} className="text-sm font-medium text-heading">{label}</label>
      <input
        {...props}
        id={inputId}
        aria-invalid={Boolean(error)}
        aria-describedby={message ? descriptionId : undefined}
        className={cn(
          'min-h-11 w-full rounded-control border border-border bg-white px-3.5 text-sm text-heading placeholder:text-muted transition-colors duration-ui focus-visible:border-accent focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-900/10 disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted',
          error && 'border-error focus-visible:border-error focus-visible:ring-red-900/10',
          className,
        )}
      />
      {message && <p id={descriptionId} className={cn('text-xs leading-5', error ? 'text-error' : 'text-secondary')}>{message}</p>}
    </div>
  )
}
