import { ChartNoAxesColumn } from 'lucide-react'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'

function ResultsPage() {
  return (
    <section aria-labelledby="results-heading">
      <div className="mb-8">
        <h1 id="results-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Analysis results</h1>
      </div>
      <WorkspaceEmptyState
        icon={ChartNoAxesColumn}
        title="No results yet"
        description="Your analysis results will appear here after you compare a resume with a job description."
        actionLabel="Start analysis"
        actionTo="/analyze"
      />
    </section>
  )
}

export default ResultsPage
