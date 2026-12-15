import { AnalysisForm } from '../components/analysis/AnalysisForm'

function AnalyzePage() {
  return (
    <section aria-labelledby="analyze-heading">
      <div className="mb-8">
        <h1 id="analyze-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Resume analysis</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Compare your resume with a job description to discover matching skills and opportunities to improve.</p>
      </div>
      <div className="max-w-[840px] rounded-panel border border-border bg-white p-4 shadow-card sm:p-6 lg:p-7">
        <AnalysisForm />
      </div>
    </section>
  )
}

export default AnalyzePage
