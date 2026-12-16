import { Check, Minus } from 'lucide-react'
import { Badge } from '../ui'
import type { SkillResumeStatus } from '../../lib/resultsUtils'

export function SkillStatusBadge({ status }: { status: SkillResumeStatus }) {
  return status === 'matched' ? (
    <Badge variant="success" className="gap-1.5"><Check aria-hidden="true" className="size-3.5" />Matched</Badge>
  ) : (
    <Badge variant="warning" className="gap-1.5"><Minus aria-hidden="true" className="size-3.5" />Not detected</Badge>
  )
}
