import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import axios from 'axios'
import { analyzeMatch, MatchApiError } from '../api/matches'
import { checkRecommendationHealth, generateCareerRecommendations, RecommendationApiError } from '../api/recommendations'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import type { RecommendationAnalysisResponse, RecommendationGenerationStatus, RecommendationHealth } from '../types/recommendations'
import { AnalysisContext, type AnalysisStatus } from './analysisContextTypes'

export function AnalysisProvider({ children }: { children: ReactNode }) {
  const [result, setResult] = useState<MatchAnalysisResponse | null>(null)
  const [status, setStatus] = useState<AnalysisStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<AnalysisFormErrors>({})
  const [retryable, setRetryable] = useState(false)
  const [reviewedGapIds, setReviewedGapIds] = useState<string[]>([])
  const [recommendationStatus, setRecommendationStatus] = useState<RecommendationGenerationStatus>('idle')
  const [recommendationResult, setRecommendationResult] = useState<RecommendationAnalysisResponse | null>(null)
  const [recommendationError, setRecommendationError] = useState<string | null>(null)
  const [recommendationHealth, setRecommendationHealth] = useState<RecommendationHealth | null>(null)
  const [recommendationHealthFailed, setRecommendationHealthFailed] = useState(false)
  const [recommendationInputAvailable, setRecommendationInputAvailable] = useState(false)
  const activeController = useRef<AbortController | null>(null)
  const requestId = useRef(0)
  const resultRef = useRef<MatchAnalysisResponse | null>(null)
  const analysisInput = useRef<AnalysisSubmissionPayload | null>(null)
  const recommendationController = useRef<AbortController | null>(null)
  const recommendationRequestId = useRef(0)

  const resetRecommendations = useCallback(() => {
    recommendationRequestId.current += 1
    recommendationController.current?.abort()
    recommendationController.current = null
    setRecommendationStatus('idle')
    setRecommendationResult(null)
    setRecommendationError(null)
    setRecommendationHealth(null)
    setRecommendationHealthFailed(false)
  }, [])

  const cancelRecommendationGeneration = useCallback(() => {
    if (!recommendationController.current) return
    recommendationRequestId.current += 1
    recommendationController.current.abort()
    recommendationController.current = null
    setRecommendationStatus('cancelled')
    setRecommendationError(null)
  }, [])

  const generateRecommendations = useCallback(async (): Promise<boolean> => {
    const payload = analysisInput.current
    const analysisAtRequest = resultRef.current
    if (!payload || !analysisAtRequest || recommendationController.current) return false

    const controller = new AbortController()
    recommendationController.current = controller
    const currentRequestId = ++recommendationRequestId.current
    setRecommendationStatus('checking')
    setRecommendationError(null)
    setRecommendationHealth(null)
    setRecommendationHealthFailed(false)

    try {
      try {
        const health = await checkRecommendationHealth(controller.signal)
        if (currentRequestId !== recommendationRequestId.current) return false
        setRecommendationHealth(health)
      } catch (healthError: unknown) {
        if (axios.isCancel(healthError) || currentRequestId !== recommendationRequestId.current) return false
        // Health is advisory; the backend may still return its rule-based fallback.
        setRecommendationHealthFailed(true)
      }

      if (currentRequestId !== recommendationRequestId.current || resultRef.current !== analysisAtRequest) return false
      setRecommendationStatus('generating')
      const response = await generateCareerRecommendations(payload, controller.signal)
      if (currentRequestId !== recommendationRequestId.current || resultRef.current !== analysisAtRequest) return false
      setRecommendationResult(response)
      const hasCoreGuidance = response.recommendations.career_assessment.trim().length > 0
        && response.recommendations.resume_improvements.length > 0
        && response.recommendations.project_ideas.length > 0
      setRecommendationStatus(!hasCoreGuidance
        ? 'partial'
        : response.recommendations.source === 'ollama' ? 'success' : 'fallback')
      return true
    } catch (requestError: unknown) {
      if (currentRequestId !== recommendationRequestId.current) return false
      if (axios.isCancel(requestError)) {
        setRecommendationStatus('cancelled')
        setRecommendationError(null)
      } else {
        setRecommendationStatus('error')
        setRecommendationError(requestError instanceof RecommendationApiError
          ? requestError.message
          : 'Recommendations could not be generated. Please try again.')
      }
      return false
    } finally {
      if (currentRequestId === recommendationRequestId.current) recommendationController.current = null
    }
  }, [])

  const cancelAnalysis = useCallback(() => {
    requestId.current += 1
    activeController.current?.abort()
    activeController.current = null
    setStatus((current) => current === 'loading' ? (resultRef.current ? 'success' : 'idle') : current)
    setError(null)
    setFieldErrors({})
    setRetryable(false)
  }, [])

  const clearRequestError = useCallback(() => {
    setFieldErrors({})
    setError(null)
    setRetryable(false)
    setStatus((current) => current === 'error' ? (resultRef.current ? 'success' : 'idle') : current)
  }, [])

  const clearAnalysis = useCallback(() => {
    requestId.current += 1
    activeController.current?.abort()
    activeController.current = null
    setResult(null)
    resultRef.current = null
    setStatus('idle')
    setError(null)
    setFieldErrors({})
    setRetryable(false)
    setReviewedGapIds([])
    analysisInput.current = null
    setRecommendationInputAvailable(false)
    resetRecommendations()
  }, [resetRecommendations])

  const setGapReviewed = useCallback((gapId: string, reviewed: boolean) => {
    setReviewedGapIds((current) => {
      if (reviewed) return current.includes(gapId) ? current : [...current, gapId]
      return current.filter((currentId) => currentId !== gapId)
    })
  }, [])

  const resetReviewedGaps = useCallback(() => setReviewedGapIds([]), [])

  const analyze = useCallback(async (payload: AnalysisSubmissionPayload): Promise<boolean> => {
    activeController.current?.abort()
    const controller = new AbortController()
    activeController.current = controller
    const currentRequestId = ++requestId.current
    setStatus('loading')
    setError(null)
    setFieldErrors({})
    setRetryable(false)

    try {
      const analysis = await analyzeMatch(payload, controller.signal)
      if (currentRequestId !== requestId.current) return false
      resultRef.current = analysis
      setResult(analysis)
      analysisInput.current = payload
      setRecommendationInputAvailable(true)
      setReviewedGapIds([])
      resetRecommendations()
      setStatus('success')
      return true
    } catch (requestError: unknown) {
      if (currentRequestId !== requestId.current) return false
      if (axios.isCancel(requestError)) {
        setStatus(resultRef.current ? 'success' : 'idle')
        return false
      }

      if (requestError instanceof MatchApiError) {
        setError(requestError.message)
        setFieldErrors(requestError.fieldErrors ?? {})
        setRetryable(requestError.retryable)
      } else {
        setError('The analysis could not be completed. Please try again.')
        setRetryable(true)
      }
      setStatus('error')
      return false
    } finally {
      if (currentRequestId === requestId.current) activeController.current = null
    }
  }, [resetRecommendations])

  useEffect(() => () => {
    requestId.current += 1
    activeController.current?.abort()
    activeController.current = null
    recommendationRequestId.current += 1
    recommendationController.current?.abort()
    recommendationController.current = null
  }, [])

  return (
    <AnalysisContext.Provider value={{ result, status, error, fieldErrors, retryable, reviewedGapIds, recommendationStatus, recommendationResult, recommendationError, recommendationHealth, recommendationHealthFailed, recommendationInputAvailable, analyze, cancelAnalysis, clearAnalysis, clearRequestError, setGapReviewed, resetReviewedGaps, generateRecommendations, cancelRecommendationGeneration }}>
      {children}
    </AnalysisContext.Provider>
  )
}
