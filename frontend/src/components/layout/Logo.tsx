import { cn } from '../../lib/utils'

export interface LogoProps {
  compact?: boolean
  className?: string
}

export function Logo({ compact = false, className }: LogoProps) {
  return (
    <div role="img" aria-label="CareerLens AI" className={cn('inline-flex shrink-0 items-center gap-2.5 text-heading', className)}>
      <svg aria-hidden="true" viewBox="0 0 32 32" className="size-7" fill="none">
        <circle cx="13.5" cy="13.5" r="9" stroke="currentColor" strokeWidth="1.8" />
        <circle cx="13.5" cy="13.5" r="4" stroke="currentColor" strokeWidth="1.5" />
        <path d="m20 20 7 7" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        <circle cx="13.5" cy="13.5" r="1.25" fill="#047857" />
      </svg>
      {!compact && (
        <span className="text-[15px] font-semibold tracking-tight">
          CareerLens <span className="font-normal text-muted">AI</span>
        </span>
      )}
    </div>
  )
}
