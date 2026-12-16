import { createContext } from 'react'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import type { RecommendationAnalysisResponse, RecommendationGenerationStatus, RecommendationHealth } from '../types/recommendations'

export type AnalysisStatus = 'idle' | 'loading' | 'success' | 'error'

export interface AnalysisContextValue {
  result: MatchAnalysisResponse | null
  status: AnalysisStatus
  error: string | null
  fieldErrors: AnalysisFormErrors
  retryable: boolean
  reviewedGapIds: string[]
  recommendationStatus: RecommendationGenerationStatus
  recommendationResult: RecommendationAnalysisResponse | null
  recommendationError: string | null
  recommendationHealth: RecommendationHealth | null
  recommendationHealthFailed: boolean
  recommendationInputAvailable: boolean
  analyze: (payload: AnalysisSubmissionPayload) => Promise<boolean>
  cancelAnalysis: () => void
  clearAnalysis: () => void
  clearRequestError: () => void
  setGapReviewed: (gapId: string, reviewed: boolean) => void
  resetReviewedGaps: () => void
  generateRecommendations: () => Promise<boolean>
  cancelRecommendationGeneration: () => void
}

export const AnalysisContext = createContext<AnalysisContextValue | null>(null)
