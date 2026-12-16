import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAnalysis } from '../../context/useAnalysis'
import type { MatchAnalysisResponse } from '../../types/match'

export function ResultsHeader({ result }: { result: MatchAnalysisResponse }) {
  const { clearAnalysis } = useAnalysis()
  const jobTitle = result.job_title?.trim()

  return (
    <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
      <div className="min-w-0">
        <h1 id="results-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Analysis results</h1>
        <p className="mt-2 break-words text-sm text-secondary">Resume match for <span className="font-medium text-heading">{jobTitle || 'the supplied job description'}</span></p>
      </div>
      <Link
        to="/analyze"
        onClick={clearAnalysis}
        className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 rounded-control bg-primary px-3.5 text-sm font-medium text-white transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
      >
        New analysis <ArrowRight aria-hidden="true" className="size-4" />
      </Link>
    </header>
  )
}
