import { LoaderCircle } from 'lucide-react'
import { cn } from '../../lib/utils'

export interface SpinnerProps {
  size?: 'small' | 'medium' | 'large'
  label?: string
  className?: string
}

const sizes = { small: 'size-4', medium: 'size-6', large: 'size-9' }

export function Spinner({ size = 'medium', label = 'Loading', className }: SpinnerProps) {
  return (
    <span role="status" className={cn('inline-flex items-center gap-2 text-sm text-secondary', className)}>
      <LoaderCircle aria-hidden="true" className={cn('animate-spin text-accent', sizes[size])} />
      <span className="sr-only">{label}</span>
    </span>
  )
}
