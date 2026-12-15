import { cn } from '../../lib/utils'

export type ProgressColor = 'primary' | 'success' | 'warning' | 'danger'

export interface ProgressBarProps {
  value: number
  label: string
  color?: ProgressColor
  showPercentage?: boolean
  className?: string
}

const colorClasses: Record<ProgressColor, string> = {
  primary: 'bg-primary',
  success: 'bg-accent',
  warning: 'bg-warning',
  danger: 'bg-error',
}

export function ProgressBar({ value, label, color = 'primary', showPercentage = false, className }: ProgressBarProps) {
  const safeValue = Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0
  const displayedValue = Math.round(safeValue)

  return (
    <div className={cn('grid gap-2', className)}>
      <div className="flex items-center justify-between gap-4 text-sm">
        <span className="font-medium text-heading">{label}</span>
        {showPercentage && <span className="tabular-nums text-secondary">{displayedValue}%</span>}
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-subtle"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={displayedValue}
      >
        <div className={cn('h-full rounded-full transition-[width] duration-ui', colorClasses[color])} style={{ width: `${safeValue}%` }} />
      </div>
    </div>
  )
}
