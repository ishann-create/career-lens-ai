import { createContext } from 'react'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import type { RecommendationAnalysisResponse, RecommendationGenerationStatus, RecommendationHealth } from '../types/recommendations'
import type { InterviewDifficulty, InterviewResponse, InterviewStatus, InterviewView } from '../types/interviews'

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
  interviewInputAvailable: boolean
  interviewDifficulty: InterviewDifficulty
  interviewQuestionCount: number
  includeInterviewAnswers: boolean
  interviewStatus: InterviewStatus
  interviewView: InterviewView
  interviewResponse: InterviewResponse | null
  interviewError: string | null
  interviewCurrentIndex: number
  interviewAnswers: Record<number, string>
  practicedQuestionIds: number[]
  revealedHintIds: number[]
  viewedHintIds: number[]
  revealedSampleAnswerIds: number[]
  viewedSampleAnswerIds: number[]
  analyze: (payload: AnalysisSubmissionPayload) => Promise<boolean>
  cancelAnalysis: () => void
  clearAnalysis: () => void
  clearRequestError: () => void
  setGapReviewed: (gapId: string, reviewed: boolean) => void
  resetReviewedGaps: () => void
  generateRecommendations: (externalAiConsent?: boolean) => Promise<boolean>
  cancelRecommendationGeneration: () => void
  setInterviewDifficulty: (difficulty: InterviewDifficulty) => void
  setInterviewQuestionCount: (count: number) => void
  setIncludeInterviewAnswers: (include: boolean) => void
  generateInterview: (externalAiConsent?: boolean) => Promise<boolean>
  cancelInterviewGeneration: () => void
  setInterviewView: (view: InterviewView) => void
  setInterviewCurrentIndex: (index: number) => void
  continueInterviewPractice: () => boolean
  reviewInterviewQuestions: () => boolean
  setInterviewAnswer: (questionId: number, answer: string) => void
  setQuestionPracticed: (questionId: number, practiced: boolean) => void
  toggleInterviewHint: (questionId: number) => void
  toggleInterviewSampleAnswer: (questionId: number) => void
  startNewInterviewSession: () => void
}

export const AnalysisContext = createContext<AnalysisContextValue | null>(null)
