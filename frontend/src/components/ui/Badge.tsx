import { cva, type VariantProps } from 'class-variance-authority'
import type { HTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

const badgeStyles = cva('inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium', {
  variants: {
    variant: {
      default: 'bg-subtle text-secondary',
      success: 'bg-success-background text-success',
      warning: 'bg-warning-background text-warning',
      danger: 'bg-error-background text-error',
      neutral: 'bg-subtle text-muted',
    },
  },
  defaultVariants: { variant: 'default' },
})

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeStyles> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span {...props} className={cn(badgeStyles({ variant }), className)} />
}
