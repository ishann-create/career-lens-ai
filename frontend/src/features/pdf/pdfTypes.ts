import type { CareerRecommendations } from '../../types/recommendations'
import type { MatchResultData } from '../../types/match'

export interface PdfRecommendationOption {
  id: string
  label: string
  createdAt?: string
  recommendations: CareerRecommendations
}

export interface AnalysisPdfReport {
  result: MatchResultData
  analysisCreatedAt?: string
  generatedAt: string
  recommendation?: PdfRecommendationOption
}
