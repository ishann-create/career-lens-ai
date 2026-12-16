import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import axios from 'axios'
import { analyzeMatch, MatchApiError } from '../api/matches'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import { AnalysisContext, type AnalysisStatus } from './analysisContextTypes'

export function AnalysisProvider({ children }: { children: ReactNode }) {
  const [result, setResult] = useState<MatchAnalysisResponse | null>(null)
  const [status, setStatus] = useState<AnalysisStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<AnalysisFormErrors>({})
  const [retryable, setRetryable] = useState(false)
  const [reviewedGapIds, setReviewedGapIds] = useState<string[]>([])
  const activeController = useRef<AbortController | null>(null)
  const requestId = useRef(0)
  const resultRef = useRef<MatchAnalysisResponse | null>(null)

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
  }, [])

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
      setReviewedGapIds([])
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
  }, [])

  useEffect(() => () => {
    requestId.current += 1
    activeController.current?.abort()
    activeController.current = null
  }, [])

  return (
    <AnalysisContext.Provider value={{ result, status, error, fieldErrors, retryable, reviewedGapIds, analyze, cancelAnalysis, clearAnalysis, clearRequestError, setGapReviewed, resetReviewedGaps }}>
      {children}
    </AnalysisContext.Provider>
  )
}
