import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import axios from 'axios'
import { analyzeMatch, MatchApiError } from '../api/matches'
import { checkRecommendationHealth, generateCareerRecommendations, RecommendationApiError } from '../api/recommendations'
import { generateInterviewQuestions, InterviewApiError } from '../api/interviews'
import { generateSavedRecommendations } from '../api/savedGuidance'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import type { RecommendationAnalysisResponse, RecommendationGenerationStatus, RecommendationHealth } from '../types/recommendations'
import type { InterviewDifficulty, InterviewResponse, InterviewStatus, InterviewView } from '../types/interviews'
import { getFirstUnpracticedQuestionIndex } from '../lib/interviewSessionUtils'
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
  const [interviewInputAvailable, setInterviewInputAvailable] = useState(false)
  const [interviewDifficulty, setInterviewDifficulty] = useState<InterviewDifficulty>('intermediate')
  const [interviewQuestionCount, setInterviewQuestionCount] = useState(3)
  const [includeInterviewAnswers, setIncludeInterviewAnswers] = useState(true)
  const [interviewStatus, setInterviewStatus] = useState<InterviewStatus>('configuration')
  const [interviewView, setInterviewViewState] = useState<InterviewView>('practice')
  const [interviewResponse, setInterviewResponse] = useState<InterviewResponse | null>(null)
  const [interviewError, setInterviewError] = useState<string | null>(null)
  const [interviewCurrentIndex, setInterviewCurrentIndexState] = useState(0)
  const [interviewAnswers, setInterviewAnswers] = useState<Record<number, string>>({})
  const [practicedQuestionIds, setPracticedQuestionIds] = useState<number[]>([])
  const [revealedHintIds, setRevealedHintIds] = useState<number[]>([])
  const [viewedHintIds, setViewedHintIds] = useState<number[]>([])
  const [revealedSampleAnswerIds, setRevealedSampleAnswerIds] = useState<number[]>([])
  const [viewedSampleAnswerIds, setViewedSampleAnswerIds] = useState<number[]>([])
  const activeController = useRef<AbortController | null>(null)
  const requestId = useRef(0)
  const resultRef = useRef<MatchAnalysisResponse | null>(null)
  const analysisInput = useRef<AnalysisSubmissionPayload | null>(null)
  const recommendationController = useRef<AbortController | null>(null)
  const recommendationRequestId = useRef(0)
  const interviewController = useRef<AbortController | null>(null)
  const interviewRequestId = useRef(0)

  const resetInterviewSession = useCallback((resetConfiguration = true) => {
    interviewRequestId.current += 1
    interviewController.current?.abort()
    interviewController.current = null
    setInterviewStatus('configuration')
    setInterviewViewState('practice')
    setInterviewResponse(null)
    setInterviewError(null)
    setInterviewCurrentIndexState(0)
    setInterviewAnswers({})
    setPracticedQuestionIds([])
    setRevealedHintIds([])
    setViewedHintIds([])
    setRevealedSampleAnswerIds([])
    setViewedSampleAnswerIds([])
    if (resetConfiguration) {
      setInterviewDifficulty('intermediate')
      setInterviewQuestionCount(3)
      setIncludeInterviewAnswers(true)
    }
  }, [])

  const cancelInterviewGeneration = useCallback(() => {
    if (!interviewController.current) return
    interviewRequestId.current += 1
    interviewController.current.abort()
    interviewController.current = null
    setInterviewStatus('cancelled')
    setInterviewError(null)
  }, [])

  const generateInterview = useCallback(async (externalAiConsent = false): Promise<boolean> => {
    const payload = analysisInput.current
    const analysisAtRequest = resultRef.current
    if (!payload || !analysisAtRequest || interviewController.current) return false

    const controller = new AbortController()
    interviewController.current = controller
    const currentRequestId = ++interviewRequestId.current
    setInterviewStatus('generating')
    setInterviewError(null)

    try {
      const response = await generateInterviewQuestions({
        analysis: payload,
        difficulty: interviewDifficulty,
        question_count: interviewQuestionCount,
        include_answers: includeInterviewAnswers,
        external_ai_consent: externalAiConsent,
      }, controller.signal)
      if (currentRequestId !== interviewRequestId.current || resultRef.current !== analysisAtRequest) return false
      setInterviewResponse(response)
      setInterviewCurrentIndexState(0)
      setInterviewAnswers({})
      setPracticedQuestionIds([])
      setRevealedHintIds([])
      setViewedHintIds([])
      setRevealedSampleAnswerIds([])
      setViewedSampleAnswerIds([])
      setInterviewViewState('practice')
      setInterviewStatus('practicing')
      return true
    } catch (requestError: unknown) {
      if (currentRequestId !== interviewRequestId.current) return false
      if (axios.isCancel(requestError)) {
        setInterviewStatus('cancelled')
        setInterviewError(null)
      } else {
        setInterviewStatus('error')
        setInterviewError(requestError instanceof InterviewApiError
          ? requestError.message
          : 'Interview questions could not be generated. Please try again.')
      }
      return false
    } finally {
      if (currentRequestId === interviewRequestId.current) interviewController.current = null
    }
  }, [includeInterviewAnswers, interviewDifficulty, interviewQuestionCount])

  const setInterviewView = useCallback((view: InterviewView) => {
    setInterviewViewState(view)
    setInterviewStatus(view === 'summary' ? 'summary' : 'practicing')
  }, [])

  const setInterviewCurrentIndex = useCallback((index: number) => {
    const questionCount = interviewResponse?.questions.length ?? 0
    if (questionCount === 0 || !Number.isFinite(index)) return
    setInterviewCurrentIndexState(Math.max(0, Math.min(questionCount - 1, Math.floor(index))))
    setInterviewViewState('practice')
    setInterviewStatus('practicing')
  }, [interviewResponse])

  const continueInterviewPractice = useCallback((): boolean => {
    if (!interviewResponse) return false
    const nextIndex = getFirstUnpracticedQuestionIndex(interviewResponse.questions, practicedQuestionIds)
    if (nextIndex === null) return false
    setInterviewCurrentIndexState(nextIndex)
    setInterviewViewState('practice')
    setInterviewStatus('practicing')
    return true
  }, [interviewResponse, practicedQuestionIds])

  const reviewInterviewQuestions = useCallback((): boolean => {
    if (!interviewResponse || interviewResponse.questions.length === 0) return false
    setInterviewCurrentIndexState(0)
    setInterviewViewState('practice')
    setInterviewStatus('practicing')
    return true
  }, [interviewResponse])

  const setInterviewAnswer = useCallback((questionId: number, answer: string) => {
    setInterviewAnswers((current) => ({ ...current, [questionId]: answer }))
  }, [])

  const setQuestionPracticed = useCallback((questionId: number, practiced: boolean) => {
    setPracticedQuestionIds((current) => practiced
      ? current.includes(questionId) ? current : [...current, questionId]
      : current.filter((id) => id !== questionId))
  }, [])

  const toggleInterviewHint = useCallback((questionId: number) => {
    if (revealedHintIds.includes(questionId)) {
      setRevealedHintIds((current) => current.filter((id) => id !== questionId))
      return
    }
    setRevealedHintIds((current) => current.includes(questionId) ? current : [...current, questionId])
    setViewedHintIds((current) => current.includes(questionId) ? current : [...current, questionId])
  }, [revealedHintIds])

  const toggleInterviewSampleAnswer = useCallback((questionId: number) => {
    if (revealedSampleAnswerIds.includes(questionId)) {
      setRevealedSampleAnswerIds((current) => current.filter((id) => id !== questionId))
      return
    }
    setRevealedSampleAnswerIds((current) => current.includes(questionId) ? current : [...current, questionId])
    setViewedSampleAnswerIds((current) => current.includes(questionId) ? current : [...current, questionId])
  }, [revealedSampleAnswerIds])

  const startNewInterviewSession = useCallback(() => resetInterviewSession(false), [resetInterviewSession])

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

  const generateRecommendations = useCallback(async (externalAiConsent = false): Promise<boolean> => {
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
      const savedAnalysisId = analysisAtRequest.saved_analysis?.id
      const response = savedAnalysisId
        ? await generateSavedRecommendations(savedAnalysisId, controller.signal, externalAiConsent)
        : await generateCareerRecommendations(payload, controller.signal, externalAiConsent)
      if (currentRequestId !== recommendationRequestId.current || resultRef.current !== analysisAtRequest) return false
      const analysisResponse = 'match_report' in response
        ? response
        : { match_report: analysisAtRequest, recommendations: response.recommendations, warnings: response.warnings }
      setRecommendationResult((current) => (
        current?.recommendations.available && !analysisResponse.recommendations.available
          ? current
          : analysisResponse
      ))
      const hasCoreGuidance = analysisResponse.recommendations.career_assessment.trim().length > 0
        && analysisResponse.recommendations.resume_improvements.length > 0
        && analysisResponse.recommendations.project_ideas.length > 0
      setRecommendationStatus(!hasCoreGuidance
        ? 'partial'
        : analysisResponse.recommendations.source !== 'rule_based_fallback' ? 'success' : 'fallback')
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
    setInterviewInputAvailable(false)
    resetRecommendations()
    resetInterviewSession()
  }, [resetRecommendations, resetInterviewSession])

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
      setInterviewInputAvailable(true)
      setReviewedGapIds([])
      resetRecommendations()
      resetInterviewSession()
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
  }, [resetRecommendations, resetInterviewSession])

  useEffect(() => () => {
    requestId.current += 1
    activeController.current?.abort()
    activeController.current = null
    recommendationRequestId.current += 1
    recommendationController.current?.abort()
    recommendationController.current = null
    interviewRequestId.current += 1
    interviewController.current?.abort()
    interviewController.current = null
  }, [])

  return (
    <AnalysisContext.Provider value={{ result, status, error, fieldErrors, retryable, reviewedGapIds, recommendationStatus, recommendationResult, recommendationError, recommendationHealth, recommendationHealthFailed, recommendationInputAvailable, interviewInputAvailable, interviewDifficulty, interviewQuestionCount, includeInterviewAnswers, interviewStatus, interviewView, interviewResponse, interviewError, interviewCurrentIndex, interviewAnswers, practicedQuestionIds, revealedHintIds, viewedHintIds, revealedSampleAnswerIds, viewedSampleAnswerIds, analyze, cancelAnalysis, clearAnalysis, clearRequestError, setGapReviewed, resetReviewedGaps, generateRecommendations, cancelRecommendationGeneration, setInterviewDifficulty, setInterviewQuestionCount, setIncludeInterviewAnswers, generateInterview, cancelInterviewGeneration, setInterviewView, setInterviewCurrentIndex, continueInterviewPractice, reviewInterviewQuestions, setInterviewAnswer, setQuestionPracticed, toggleInterviewHint, toggleInterviewSampleAnswer, startNewInterviewSession }}>
      {children}
    </AnalysisContext.Provider>
  )
}
