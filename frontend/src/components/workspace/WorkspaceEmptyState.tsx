import type { LucideIcon } from 'lucide-react'
import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'

interface WorkspaceEmptyStateProps {
  icon: LucideIcon
  title: string
  description: string
  actionLabel?: string
  actionTo?: string
}

export function WorkspaceEmptyState({ icon: Icon, title, description, actionLabel, actionTo }: WorkspaceEmptyStateProps) {
  return (
    <div className="flex min-h-[280px] flex-col items-center justify-center border-t border-border px-4 py-12 text-center">
      <Icon aria-hidden="true" className="size-7 text-muted" strokeWidth={1.5} />
      <h2 className="mt-4 text-base font-medium tracking-tight text-heading">{title}</h2>
      <p className="mt-2 max-w-md text-sm leading-6 text-secondary">{description}</p>
      {actionLabel && actionTo && (
        <Link to={actionTo} className="mt-5 inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-accent transition-colors duration-ui hover:bg-accent-background focus-visible:outline-offset-2">
          {actionLabel}<ArrowRight aria-hidden="true" className="size-4" />
        </Link>
      )}
    </div>
  )
}
