import { useId, useState } from 'react'
import { Info } from 'lucide-react'

interface MetricInfoProps {
  label: string
  children: string
}

/** A click/tap disclosure that makes metric descriptions available without hover. */
export function MetricInfo({ label, children }: MetricInfoProps) {
  const [open, setOpen] = useState(false)
  const descriptionId = useId()

  return (
    <span className="relative inline-flex align-middle">
      <button
        type="button"
        aria-label={`${open ? 'Hide' : 'Show'} explanation for ${label}`}
        aria-expanded={open}
        aria-controls={descriptionId}
        aria-describedby={open ? descriptionId : undefined}
        onClick={() => setOpen((current) => !current)}
        className="inline-flex size-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent"
      >
        <Info aria-hidden="true" className="size-4" />
      </button>
      <span id={descriptionId} role="note" hidden={!open} className="absolute right-0 top-full z-20 mt-1 w-64 max-w-[calc(100vw-3rem)] rounded-control border border-border bg-white px-2.5 py-2 text-left text-xs font-normal leading-5 text-secondary shadow-card">{children}</span>
    </span>
  )
}
