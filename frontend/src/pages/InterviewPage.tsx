import { MessageSquareText } from 'lucide-react'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'

function InterviewPage() {
  return (
    <section aria-labelledby="interview-heading">
      <div className="mb-8">
        <h1 id="interview-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Interview preparation</h1>
      </div>
      <WorkspaceEmptyState
        icon={MessageSquareText}
        title="Practice questions will appear here"
        description="Interview questions will be generated based on a completed analysis."
        actionLabel="Start analysis"
        actionTo="/analyze"
      />
    </section>
  )
}

export default InterviewPage
