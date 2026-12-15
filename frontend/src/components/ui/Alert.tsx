import { AlertCircle, CheckCircle2, Info, TriangleAlert, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '../../lib/utils'

export type AlertVariant = 'success' | 'warning' | 'error' | 'information'

export interface AlertProps {
  variant: AlertVariant
  title: string
  children?: ReactNode
  onDismiss?: () => void
  className?: string
}

const alertStyles: Record<AlertVariant, { container: string; icon: typeof Info }> = {
  success: { container: 'border-green-200 bg-success-background text-success', icon: CheckCircle2 },
  warning: { container: 'border-amber-200 bg-warning-background text-warning', icon: TriangleAlert },
  error: { container: 'border-red-200 bg-error-background text-error', icon: AlertCircle },
  information: { container: 'border-border bg-info-background text-info', icon: Info },
}

export function Alert({ variant, title, children, onDismiss, className }: AlertProps) {
  const { container, icon: Icon } = alertStyles[variant]
  return (
    <div
      className={cn('flex items-start gap-3 rounded-control border px-3.5 py-3', container, className)}
      role={variant === 'error' ? 'alert' : 'status'}
    >
      <Icon aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{title}</p>
        {children && <div className="mt-0.5 text-sm leading-5 opacity-90">{children}</div>}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label={`Dismiss ${title}`}
          className="-mr-1 -mt-1 rounded-md p-1 opacity-70 transition-opacity hover:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-1"
        >
          <X aria-hidden="true" className="size-4" />
        </button>
      )}
    </div>
  )
}
