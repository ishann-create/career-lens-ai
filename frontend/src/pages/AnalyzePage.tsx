import { FileText } from 'lucide-react'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'

function AnalyzePage() {
  return (
    <section aria-labelledby="analyze-heading">
      <div className="mb-8">
        <h1 id="analyze-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Resume analysis</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Compare your resume with a job description to understand your strengths and skill gaps.</p>
      </div>
      <WorkspaceEmptyState
        icon={FileText}
        title="Your analysis workspace"
        description="This is where you will add your resume and the job description for a role you are considering."
      />
    </section>
  )
}

export default AnalyzePage
