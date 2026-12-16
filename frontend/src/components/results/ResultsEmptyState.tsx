import { ChartNoAxesColumn } from 'lucide-react'
import { WorkspaceEmptyState } from '../workspace/WorkspaceEmptyState'

export function ResultsEmptyState() {
  return (
    <WorkspaceEmptyState
      icon={ChartNoAxesColumn}
      title="No results yet"
      description="Your analysis results will appear here after you compare a resume with a job description. Results stay in memory and are cleared when you refresh the page."
      actionLabel="Start analysis"
      actionTo="/analyze"
    />
  )
}
