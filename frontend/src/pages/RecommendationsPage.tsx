import { Lightbulb } from 'lucide-react'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'

function RecommendationsPage() {
  return (
    <section aria-labelledby="recommendations-heading">
      <div className="mb-8">
        <h1 id="recommendations-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Career recommendations</h1>
      </div>
      <WorkspaceEmptyState
        icon={Lightbulb}
        title="Recommendations come after analysis"
        description="Personalized recommendations will be available after you complete a resume and job description analysis."
        actionLabel="Start analysis"
        actionTo="/analyze"
      />
    </section>
  )
}

export default RecommendationsPage
