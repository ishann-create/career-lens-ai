import axios from 'axios'
import { getAuthenticationCsrfToken } from './auth'
import { apiClient, getRateLimitMessage } from './client'
import type { AnalysisSubmissionPayload } from '../types/analysis'
import type { MatchAnalysisResponse } from '../types/match'
import type { MatchResultData } from '../types/match'

export interface MatchApiErrorOptions {
  status?: number
  fieldErrors?: Partial<Record<'file' | 'job_title' | 'job_description', string>>
  retryable: boolean
}

export class MatchApiError extends Error {
  readonly status: number | undefined
  readonly fieldErrors: MatchApiErrorOptions['fieldErrors']
  readonly retryable: boolean

  constructor(message: string, options: MatchApiErrorOptions) {
    super(message)
    this.name = 'MatchApiError'
    this.status = options.status
    this.fieldErrors = options.fieldErrors
    this.retryable = options.retryable
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || isNumber(value)
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString)
}

function isNumberRecord(value: unknown): value is Record<string, number> {
  return isRecord(value) && Object.values(value).every(isNumber)
}

function isSkillGapItem(value: unknown): boolean {
  return isRecord(value)
    && isString(value.skill)
    && isString(value.category)
    && isString(value.priority)
    && isString(value.requirement_type)
    && isString(value.reason)
    && isStringArray(value.suggested_foundations)
    && isStringArray(value.foundations_already_detected)
    && isStringArray(value.foundations_not_detected)
}

function isCategoryGap(value: unknown): boolean {
  return isRecord(value)
    && isNumber(value.total_job_skills)
    && isStringArray(value.matched_skills)
    && isStringArray(value.missing_skills)
    && isNullableNumber(value.coverage_percentage)
}

function isSkillGapAnalysis(value: unknown): boolean {
  if (!isRecord(value) || !isRecord(value.summary) || !isRecord(value.category_analysis)) return false
  const summary = value.summary
  const categoryAnalysis = value.category_analysis
  const summaryFields = [
    'total_required_skills', 'matched_required_count', 'missing_required_count',
    'total_preferred_skills', 'matched_preferred_count', 'missing_preferred_count',
    'unclassified_gap_count', 'total_unique_missing_skills', 'relevant_strengths_count', 'additional_skills_count',
  ]
  return summaryFields.every((field) => isNumber(summary[field]))
    && Array.isArray(value.high_priority) && value.high_priority.every(isSkillGapItem)
    && Array.isArray(value.medium_priority) && value.medium_priority.every(isSkillGapItem)
    && Array.isArray(value.review_priority) && value.review_priority.every(isSkillGapItem)
    && isStringArray(value.relevant_strengths)
    && isStringArray(value.additional_skills)
    && Object.values(categoryAnalysis).every(isCategoryGap)
    && isStringArray(value.suggested_learning_order)
    && isStringArray(value.limitations)
}

/** Check the API response before rendering so a backend contract mismatch is safe. */
export function isMatchResultData(value: unknown): value is MatchResultData {
  if (!isRecord(value) || !isRecord(value.experience) || !isRecord(value.embedding)) return false

  const arrays = [
    'candidate_skills', 'required_skills', 'preferred_skills', 'unclassified_skills',
    'matched_required_skills', 'missing_required_skills', 'matched_preferred_skills',
    'missing_preferred_skills', 'matched_unclassified_skills', 'missing_unclassified_skills',
    'additional_candidate_skills', 'warnings',
  ]
  return (value.job_title === null || isString(value.job_title))
    && isNullableNumber(value.overall_score)
    && isString(value.score_status)
    && isString(value.scoring_version)
    && arrays.every((field) => isStringArray(value[field]))
    && isNumber(value.total_matched_unique_skills)
    && isNullableNumber(value.required_skill_coverage)
    && isNullableNumber(value.preferred_skill_coverage)
    && isNullableNumber(value.semantic_similarity)
    && isNullableNumber(value.semantic_component)
    && isNumberRecord(value.effective_weights)
    && isNumberRecord(value.weighted_contributions)
    && (value.experience.required_min_years === null || isNumber(value.experience.required_min_years))
    && (value.experience.required_max_years === null || isNumber(value.experience.required_max_years))
    && typeof value.experience.evaluated === 'boolean'
    && isString(value.embedding.model_name)
    && (value.embedding.dimension === null || isNumber(value.embedding.dimension))
    && (value.embedding.resume_chunks === null || isNumber(value.embedding.resume_chunks))
    && (value.embedding.job_chunks === null || isNumber(value.embedding.job_chunks))
    && typeof value.embedding.available === 'boolean'
    && isString(value.disclaimer)
    && isSkillGapAnalysis(value.skill_gap_analysis)
}

export function isMatchAnalysisResponse(value: unknown): value is MatchAnalysisResponse {
  if (!isRecord(value) || !isString(value.filename) || !isMatchResultData(value)) return false
  const saved = value.saved_analysis
  return saved === undefined || saved === null || (
    isRecord(saved)
    && isString(saved.id)
    && isString(saved.created_at)
  )
}

function getValidationFieldErrors(data: unknown): MatchApiErrorOptions['fieldErrors'] {
  if (!isRecord(data) || !Array.isArray(data.detail)) return undefined
  const fieldErrors: NonNullable<MatchApiErrorOptions['fieldErrors']> = {}
  for (const item of data.detail) {
    if (!isRecord(item) || !Array.isArray(item.loc)) continue
    const field = item.loc[item.loc.length - 1]
    if (typeof field !== 'string' || !['file', 'job_title', 'job_description'].includes(field)) continue
    const key = field as keyof typeof fieldErrors
    if (!fieldErrors[key]) fieldErrors[key] = 'Please check this field and try again.'
  }
  return Object.keys(fieldErrors).length ? fieldErrors : undefined
}

function getHttpError(error: unknown): MatchApiError {
  if (!axios.isAxiosError(error)) {
    return new MatchApiError('Something unexpected interrupted the analysis. Please try again.', { retryable: true })
  }

  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new MatchApiError('The analysis took too long. Check that the backend is running, then try again.', { retryable: true })
  }
  if (!error.response) {
    return new MatchApiError('Could not reach the analysis service. Check that the backend is running and try again.', { retryable: true })
  }

  const status = error.response.status
  if (status === 429) {
    return new MatchApiError(
      getRateLimitMessage(error.response.headers['retry-after']),
      { status, retryable: false },
    )
  }
  const messages: Record<number, string> = {
    401: 'Your session has ended. Sign in again to continue.',
    403: 'The security check could not be verified. Retry this action.',
    400: 'The backend could not read this document. Try another valid PDF or DOCX file.',
    413: 'This file is larger than the backend upload limit of 5 MB.',
    415: 'The backend accepts PDF and DOCX files only.',
    422: 'Some submitted information did not pass backend validation. Review the fields and try again.',
    500: 'The analysis service encountered an internal error. Please try again later.',
    503: 'The analysis service is temporarily unavailable. Please try again shortly.',
  }
  return new MatchApiError(messages[status] ?? 'The analysis request could not be completed. Please try again.', {
    status,
    fieldErrors: status === 422 ? getValidationFieldErrors(error.response.data) : undefined,
    retryable: status >= 500 || status === 400,
  })
}

export async function analyzeMatch(
  payload: AnalysisSubmissionPayload,
  signal?: AbortSignal,
): Promise<MatchAnalysisResponse> {
  const formData = new FormData()
  formData.append('file', payload.file)
  formData.append('job_description', payload.job_description)
  const title = payload.job_title?.trim()
  if (title) formData.append('job_title', title)
  if (payload.job_ai_consent === true) formData.append('job_ai_consent', 'true')
  formData.append('save_analysis', String(payload.save_analysis === true))

  try {
    await getAuthenticationCsrfToken()
    const response = await apiClient.post<unknown>('api/v1/matches/analyze', formData, { signal })
    if (!isMatchAnalysisResponse(response.data)) {
      throw new MatchApiError('The analysis service returned an unexpected response. Please try again later.', { retryable: true })
    }
    return response.data
  } catch (error: unknown) {
    if (axios.isCancel(error)) throw error
    if (error instanceof MatchApiError) throw error
    throw getHttpError(error)
  }
}
