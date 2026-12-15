import { createContext } from 'react'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'

export type AnalysisStatus = 'idle' | 'loading' | 'success' | 'error'

export interface AnalysisContextValue {
  result: MatchAnalysisResponse | null
  status: AnalysisStatus
  error: string | null
  fieldErrors: AnalysisFormErrors
  retryable: boolean
  analyze: (payload: AnalysisSubmissionPayload) => Promise<boolean>
  cancelAnalysis: () => void
  clearAnalysis: () => void
  clearRequestError: () => void
}

export const AnalysisContext = createContext<AnalysisContextValue | null>(null)
