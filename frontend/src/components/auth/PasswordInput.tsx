import { Eye, EyeOff } from 'lucide-react'
import { useId, useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { cn } from '../../lib/utils'

interface PasswordInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'type'> {
  label: string
  id?: string
  error?: string
  helperText?: ReactNode
  additionalDescriptionIds?: string
}

export function PasswordInput({
  label,
  id,
  error,
  helperText,
  additionalDescriptionIds,
  className,
  ...inputProps
}: PasswordInputProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const messageId = `${inputId}-message`
  const [visible, setVisible] = useState(false)
  const message = error ?? helperText

  return (
    <div className="grid gap-1.5">
      <label htmlFor={inputId} className="text-sm font-medium text-[#27272a]">
        {label}
      </label>
      <div className="relative">
        <input
          {...inputProps}
          id={inputId}
          type={visible ? 'text' : 'password'}
          aria-invalid={Boolean(error)}
          aria-describedby={
            [message ? messageId : undefined, additionalDescriptionIds]
              .filter(Boolean)
              .join(' ') || undefined
          }
          className={cn(
            'min-h-12 w-full rounded-lg border border-[#e4e4e7] bg-white py-3 pl-3.5 pr-12 text-base text-[#18181b] outline-none transition-[border-color,box-shadow] duration-150 placeholder:text-[#71717a] focus-visible:border-[#047857] focus-visible:ring-4 focus-visible:ring-emerald-900/10 disabled:cursor-not-allowed disabled:bg-[#f4f4f5] disabled:text-[#71717a] sm:text-sm',
            error && 'border-[#dc2626] focus-visible:border-[#dc2626] focus-visible:ring-red-900/10',
            className,
          )}
        />
        <button
          type="button"
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-pressed={visible}
          disabled={inputProps.disabled}
          onClick={() => setVisible((isVisible) => !isVisible)}
          className="absolute inset-y-0 right-1 inline-flex min-h-11 min-w-11 items-center justify-center self-center rounded-md text-[#71717a] transition-colors hover:text-[#18181b] focus-visible:outline-2 focus-visible:outline-offset-[-3px] focus-visible:outline-[#047857] disabled:cursor-not-allowed"
        >
          {visible ? (
            <EyeOff aria-hidden="true" className="size-[18px]" />
          ) : (
            <Eye aria-hidden="true" className="size-[18px]" />
          )}
        </button>
      </div>
      {message && (
        <p id={messageId} className={cn('text-xs leading-5', error ? 'text-[#dc2626]' : 'text-[#52525b]')}>
          {message}
        </p>
      )}
    </div>
  )
}
