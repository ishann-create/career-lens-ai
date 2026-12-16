import { useId, useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { Badge } from '../ui'
import { getCategoryLabel, type SkillGapEntry } from '../../lib/skillGapUtils'

const practicalGuidance: Record<string, string> = {
  python: 'Write a small script that reads structured data, transforms it, and includes a few focused tests.',
  javascript: 'Build a small interactive page that responds to user input and handles an empty state.',
  typescript: 'Add types to a small JavaScript function and handle an optional value safely.',
  react: 'Build a small reusable component with typed props and a clear loading or empty state.',
  html: 'Build a semantic webpage with accessible form controls.',
  css: 'Create a responsive layout using Grid and Flexbox.',
  fastapi: 'Create a small typed endpoint with input validation and a clear error response.',
  'rest apis': 'Build a small client that retrieves data from an API and handles loading and error states.',
  sql: 'Write a few queries that filter, group, and join related sample tables.',
  postgresql: 'Create a small relational schema and practise joins, constraints, and basic queries.',
  git: 'Practise a short branch, commit, and merge workflow in a local sample repository.',
  docker: 'Containerize a small application and document how to run it locally.',
  aws: 'Map a small application to suitable AWS services and document the purpose of each choice.',
  'next.js': 'Build a small page that uses a route and renders data from a server-side request.',
  redis: 'Use a local Redis instance to store and retrieve a short-lived sample value.',
  graphql: 'Design a small schema and query selected fields from a local example service.',
}

function requirementLabel(requirement: SkillGapEntry['requirement']): string {
  return requirement === 'unclear' ? 'Unclassified' : requirement[0].toUpperCase() + requirement.slice(1)
}

function priorityLabel(priority: string): string {
  if (priority === 'high') return 'Higher review priority'
  if (priority === 'medium') return 'Secondary review priority'
  if (priority === 'review') return 'Classification review'
  return `${priority} priority`
}

export function SkillGapItemCard({ gap, reviewed, onReviewedChange }: {
  gap: SkillGapEntry
  reviewed: boolean
  onReviewedChange: (reviewed: boolean) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const panelId = useId()
  const guidance = practicalGuidance[gap.skill.toLocaleLowerCase()]

  return (
    <li className="min-w-0 rounded-control border border-border bg-white">
      <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-3 p-4">
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={panelId}
          onClick={() => setExpanded((current) => !current)}
          className="flex min-h-10 min-w-0 flex-1 items-center gap-2 text-left text-sm font-semibold text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          <span className="min-w-0 break-words">{gap.skill}</span>
          {expanded ? <ChevronUp aria-hidden="true" className="size-4 shrink-0 text-muted" /> : <ChevronDown aria-hidden="true" className="size-4 shrink-0 text-muted" />}
        </button>
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Badge variant={gap.requirement === 'required' ? 'warning' : 'neutral'}>{requirementLabel(gap.requirement)}</Badge>
          <Badge variant="neutral">{priorityLabel(gap.priority)}</Badge>
          {gap.category && <span className="max-w-full break-words text-xs text-secondary">{getCategoryLabel(gap.category)}</span>}
        </div>
        <label className="flex min-h-10 cursor-pointer items-center gap-2 text-sm text-secondary sm:ml-auto">
          <input
            type="checkbox"
            checked={reviewed}
            onChange={(event) => onReviewedChange(event.currentTarget.checked)}
            className="size-4 rounded border-border accent-emerald-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          />
          <span>Mark reviewed</span>
        </label>
      </div>
      {expanded && (
        <div id={panelId} className="grid gap-4 border-t border-border bg-subtle/40 px-4 py-4 text-sm sm:grid-cols-2">
          <div>
            <h3 className="font-medium text-heading">Why review this skill?</h3>
            <p className="mt-1 leading-6 text-secondary">{gap.reason || `This skill was listed as ${requirementLabel(gap.requirement).toLowerCase()} in the job description and was not detected in the resume text.`}</p>
          </div>
          <div className="grid gap-3">
            <div>
              <h3 className="font-medium text-heading">Already have experience?</h3>
              <p className="mt-1 leading-6 text-secondary">Describe a genuine relevant project, task, or outcome. A missing resume mention does not show whether you know this skill.</p>
            </div>
            <div>
              <h3 className="font-medium text-heading">Still learning?</h3>
              <p className="mt-1 leading-6 text-secondary">{guidance || `Try a small task that uses ${gap.skill}, then note what you learned.`}</p>
              <p className="mt-1 text-xs text-muted">Curated practice guidance; not AI-generated.</p>
            </div>
          </div>
        </div>
      )}
    </li>
  )
}
