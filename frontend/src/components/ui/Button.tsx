import { cva, type VariantProps } from 'class-variance-authority'
import { LoaderCircle } from 'lucide-react'
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { cn } from '../../lib/utils'

const buttonStyles = cva(
  'inline-flex items-center justify-center gap-2 rounded-control font-semibold transition-colors duration-ui focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:pointer-events-none disabled:opacity-55',
  {
    variants: {
      variant: {
        primary: 'bg-primary text-white hover:bg-primary-hover active:bg-zinc-800',
        secondary: 'border border-border bg-white text-heading hover:bg-subtle active:bg-zinc-100',
        outline: 'border border-border bg-transparent text-heading hover:bg-subtle active:bg-zinc-100',
        ghost: 'text-secondary hover:bg-subtle hover:text-heading active:bg-zinc-100',
        danger: 'bg-error-background text-error hover:bg-red-100 active:bg-red-200',
      },
      size: {
        small: 'min-h-8 px-3 text-xs font-medium',
        medium: 'min-h-10 px-3.5 text-sm font-medium',
        large: 'min-h-11 px-4 text-sm font-medium',
      },
    },
    defaultVariants: { variant: 'primary', size: 'medium' },
  },
)

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonStyles> {
  loading?: boolean
  icon?: ReactNode
  trailingIcon?: ReactNode
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, loading = false, disabled, icon, trailingIcon, children, type = 'button', ...props },
  ref,
) {
  return (
    <button
      {...props}
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(buttonStyles({ variant, size }), className)}
    >
      {loading ? <LoaderCircle aria-hidden="true" className="size-4 animate-spin" /> : icon}
      {children}
      {!loading && trailingIcon}
    </button>
  )
})
