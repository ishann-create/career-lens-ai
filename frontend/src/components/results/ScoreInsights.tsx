import { useId, useState } from 'react'
import { ChevronDown, ChevronUp, Scale } from 'lucide-react'
import { Card } from '../ui'
import type { MatchAnalysisResponse } from '../../types/match'
import { ScoreContributionChart } from './ScoreContributionChart'
import { ScoringBreakdownTable } from './ScoringBreakdownTable'

export function ScoreInsights({ result }: { result: MatchAnalysisResponse }) {
  const [expanded, setExpanded] = useState(false)
  const panelId = useId()

  return (
    <section aria-labelledby={`${panelId}-heading`}>
      <h2 id={`${panelId}-heading`} className="sr-only">Score insights</h2>
      <Card>
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={panelId}
          onClick={() => setExpanded((current) => !current)}
          className="flex min-h-14 w-full items-center justify-between gap-3 rounded-card px-4 py-3 text-left transition-colors hover:bg-subtle/40 focus-visible:outline-2 focus-visible:outline-offset-[-3px] focus-visible:outline-accent sm:px-5"
        >
          <span className="flex min-w-0 items-center gap-3">
            <Scale aria-hidden="true" className="size-4 shrink-0 text-secondary" />
            <span>
              <span className="block text-sm font-semibold text-heading">Score insights</span>
              <span className="mt-0.5 block text-xs text-secondary">See how the backend produced this estimate.</span>
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-1 text-xs font-medium text-secondary">
            {expanded ? 'Hide details' : 'Show details'}
            {expanded ? <ChevronUp aria-hidden="true" className="size-4" /> : <ChevronDown aria-hidden="true" className="size-4" />}
          </span>
        </button>
        <div id={panelId} hidden={!expanded} className="border-t border-border px-4 py-5 sm:px-5">
          {expanded && (
            <div className="grid gap-6">
              <ScoreContributionChart result={result} />
              <ScoringBreakdownTable result={result} />
            </div>
          )}
        </div>
      </Card>
    </section>
  )
}
