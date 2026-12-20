import axios from 'axios'
import { getAuthenticationCsrfToken } from './auth'
import { apiClient, getRateLimitMessage } from './client'
import { isMatchAnalysisResponse } from './matches'
import type { AnalysisSubmissionPayload } from '../types/analysis'
import type { RecommendationAnalysisResponse, RecommendationHealth } from '../types/recommendations'

const DEFAULT_RECOMMENDATIONS_TIMEOUT_MS = 180_000
const HEALTH_TIMEOUT_MS = 10_000

function getRecommendationsTimeout(): number {
  const configuredTimeout = import.meta.env.VITE_RECOMMENDATIONS_TIMEOUT_MS?.trim()
  if (!configuredTimeout) return DEFAULT_RECOMMENDATIONS_TIMEOUT_MS
  const timeout = Number(configuredTimeout)
  if (!Number.isFinite(timeout) || timeout < 30_000 || timeout > 600_000) {
    throw new Error('VITE_RECOMMENDATIONS_TIMEOUT_MS must be between 30000 and 600000 milliseconds.')
  }
  return timeout
}

export class RecommendationApiError extends Error {
  readonly status: number | undefined

  constructor(message: string, status?: number) {
    super(message)
    this.name = 'RecommendationApiError'
    this.status = status
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString)
}

function isResumeImprovement(value: unknown): boolean {
  return isRecord(value) && isString(value.suggestion) && isString(value.rationale)
}

function isLearningRoadmapItem(value: unknown): boolean {
  return isRecord(value)
    && isString(value.skill)
    && (value.priority === 'high' || value.priority === 'medium')
    && (value.requirement_type === 'required' || value.requirement_type === 'preferred')
    && isString(value.reason)
    && isStringArray(value.suggested_foundations)
    && isString(value.action)
}

function isProjectIdea(value: unknown): boolean {
  return isRecord(value)
    && isString(value.title)
    && isString(value.description)
    && isStringArray(value.skills)
}

function isCareerRecommendations(value: unknown): boolean {
  return isRecord(value)
    && typeof value.available === 'boolean'
    && (value.source === 'ollama' || value.source === 'groq' || value.source === 'rule_based_fallback')
    && value.available === (value.source === 'ollama' || value.source === 'groq')
    && isString(value.model)
    && isString(value.career_assessment)
    && Array.isArray(value.resume_improvements) && value.resume_improvements.every(isResumeImprovement)
    && Array.isArray(value.learning_roadmap) && value.learning_roadmap.every(isLearningRoadmapItem)
    && Array.isArray(value.project_ideas) && value.project_ideas.every(isProjectIdea)
    && (value.generation_time_seconds === null || (typeof value.generation_time_seconds === 'number' && Number.isFinite(value.generation_time_seconds)))
    && isString(value.validation_status)
}

export function isRecommendationHealth(value: unknown): value is RecommendationHealth {
  return isRecord(value)
    && typeof value.available === 'boolean'
    && isString(value.configured_model)
    && typeof value.model_available === 'boolean'
    && typeof value.ready === 'boolean'
}

export function isRecommendationAnalysisResponse(value: unknown): value is RecommendationAnalysisResponse {
  return isRecord(value)
    && isMatchAnalysisResponse(value.match_report)
    && isCareerRecommendations(value.recommendations)
    && isStringArray(value.warnings)
}

function toRecommendationError(error: unknown): RecommendationApiError {
  if (!axios.isAxiosError(error)) {
    return new RecommendationApiError('Recommendations could not be generated. Please try again.')
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new RecommendationApiError('Recommendation generation took too long. You can try again.')
  }
  if (!error.response) {
    return new RecommendationApiError('Could not reach the recommendation service. Check that the backend is running.')
  }
  const status = error.response.status
  if (status === 429) {
    return new RecommendationApiError(
      getRateLimitMessage(error.response.headers['retry-after']),
      status,
    )
  }
  const messages: Record<number, string> = {
    401: 'Your session has ended. Sign in again to continue.',
    403: 'The security check could not be verified. Retry this action.',
    400: 'The backend could not read this resume. Choose a valid PDF or DOCX file.',
    413: 'The resume is larger than the backend upload limit of 5 MB.',
    415: 'The backend accepts PDF and DOCX files only.',
    422: 'The resume or job details did not pass validation. Review them in Analyze and try again.',
    500: 'The recommendation service encountered a problem. Please try again later.',
    503: 'The recommendation service is temporarily unavailable. Please try again shortly.',
  }
  return new RecommendationApiError(messages[status] ?? 'Recommendations could not be generated. Please try again.', status)
}

export async function checkRecommendationHealth(signal?: AbortSignal): Promise<RecommendationHealth> {
  try {
    const response = await apiClient.get<unknown>('api/v1/recommendations/health', {
      signal,
      timeout: HEALTH_TIMEOUT_MS,
    })
    if (!isRecommendationHealth(response.data)) {
      throw new RecommendationApiError('Recommendation service status could not be confirmed.')
    }
    return response.data
  } catch (error: unknown) {
    if (axios.isCancel(error)) throw error
    if (error instanceof RecommendationApiError) throw error
    throw toRecommendationError(error)
  }
}

/** Submit the original analysis inputs; the backend recalculates its authoritative match report. */
export async function generateCareerRecommendations(
  payload: AnalysisSubmissionPayload,
  signal?: AbortSignal,
  externalAiConsent = false,
): Promise<RecommendationAnalysisResponse> {
  const formData = new FormData()
  formData.append('file', payload.file)
  formData.append('job_description', payload.job_description)
  if (payload.job_title?.trim()) formData.append('job_title', payload.job_title.trim())
  formData.append('external_ai_consent', String(externalAiConsent))

  try {
    await getAuthenticationCsrfToken()
    const response = await apiClient.post<unknown>('api/v1/recommendations/analyze', formData, {
      signal,
      timeout: getRecommendationsTimeout(),
    })
    if (!isRecommendationAnalysisResponse(response.data)) {
      throw new RecommendationApiError('The recommendation service returned an unexpected response. Please try again.')
    }
    return response.data
  } catch (error: unknown) {
    if (axios.isCancel(error)) throw error
    if (error instanceof RecommendationApiError) throw error
    throw toRecommendationError(error)
  }
}
