import axios from 'axios'
import { getAuthenticationCsrfToken } from './auth'
import { apiClient, getRateLimitMessage } from './client'
import type { InterviewDifficulty, InterviewGenerationRequest, InterviewQuestion, InterviewResponse } from '../types/interviews'

const DEFAULT_INTERVIEW_TIMEOUT_MS = 180_000

function getInterviewTimeout(): number {
  const configuredTimeout = import.meta.env.VITE_INTERVIEW_TIMEOUT_MS?.trim()
  if (!configuredTimeout) return DEFAULT_INTERVIEW_TIMEOUT_MS
  const timeout = Number(configuredTimeout)
  if (!Number.isFinite(timeout) || timeout < 30_000 || timeout > 600_000) {
    throw new Error('VITE_INTERVIEW_TIMEOUT_MS must be between 30000 and 600000 milliseconds.')
  }
  return timeout
}

export class InterviewApiError extends Error {
  readonly status: number | undefined

  constructor(message: string, status?: number) {
    super(message)
    this.name = 'InterviewApiError'
    this.status = status
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value)
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || isFiniteNumber(value)
}

function isDifficulty(value: unknown): value is InterviewDifficulty {
  return value === 'beginner' || value === 'intermediate' || value === 'advanced'
}

function isInterviewQuestion(value: unknown): value is InterviewQuestion {
  return isRecord(value)
    && Number.isInteger(value.id) && Number(value.id) >= 1 && Number(value.id) <= 5
    && isString(value.category) && value.category.trim().length > 0
    && isNullableString(value.skill)
    && isDifficulty(value.difficulty)
    && isString(value.question) && value.question.trim().length > 0 && value.question.length <= 300
    && isString(value.hint) && value.hint.length <= 180
    && isNullableString(value.sample_answer)
    && (value.sample_answer === null || value.sample_answer.length <= 700)
    && isString(value.skill_status) && value.skill_status.trim().length > 0
}

function isDiagnostics(value: unknown): boolean {
  if (!isRecord(value)) return false
  const nullableBooleans = [value.server_available, value.model_available]
  const nullableNumbers = [value.input_token_count, value.output_token_count, value.generation_duration_seconds]
  const statusFields = ['not_started', 'passed', 'failed']
  return nullableBooleans.every((item) => item === null || typeof item === 'boolean')
    && Number.isInteger(value.generation_attempt_count) && Number(value.generation_attempt_count) >= 0
    && isNullableString(value.completion_reason)
    && nullableNumbers.every(isNullableNumber)
    && statusFields.includes(String(value.json_parsing_status))
    && statusFields.includes(String(value.schema_validation_status))
    && statusFields.includes(String(value.question_validation_status))
    && ['not_requested', 'not_started', 'passed', 'partial'].includes(String(value.sample_answer_validation_status))
    && isNullableString(value.fallback_reason)
    && isNullableString(value.exception_class)
}

/** Validate the FastAPI response before it becomes an interactive session. */
export function isInterviewResponse(value: unknown): value is InterviewResponse {
  if (!isRecord(value) || !Array.isArray(value.questions)) return false
  const questions = value.questions
  const questionIds = questions.filter(isInterviewQuestion).map((question) => question.id)
  return isNullableString(value.job_title)
    && isDifficulty(value.difficulty)
    && Number.isInteger(value.requested_questions) && Number(value.requested_questions) >= 1 && Number(value.requested_questions) <= 5
    && Number.isInteger(value.total_questions) && Number(value.total_questions) >= 1 && Number(value.total_questions) <= 5
    && Number(value.total_questions) <= Number(value.requested_questions)
    && typeof value.available === 'boolean'
    && (value.source === 'ollama' || value.source === 'groq' || value.source === 'rule_based_fallback')
    && value.available === (value.source === 'ollama' || value.source === 'groq')
    && isString(value.model)
    && questions.length === value.total_questions
    && questions.every(isInterviewQuestion)
    && questions.every((question) => question.difficulty === value.difficulty)
    && new Set(questionIds).size === questionIds.length
    && isNullableNumber(value.generation_time_seconds)
    && Array.isArray(value.warnings) && value.warnings.every(isString)
    && isDiagnostics(value.diagnostics)
}

function toInterviewError(error: unknown): InterviewApiError {
  if (!axios.isAxiosError(error)) {
    return new InterviewApiError('Interview questions could not be generated. Please try again.')
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new InterviewApiError('Question generation took too long. You can try again.')
  }
  if (!error.response) {
    return new InterviewApiError('Could not reach the interview service. Check that the backend is running.')
  }
  const status = error.response.status
  if (status === 429) {
    return new InterviewApiError(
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
    422: 'The interview settings or analysis inputs did not pass validation. Review them and try again.',
    500: 'The interview service encountered a problem. Please try again later.',
    503: 'The interview service is temporarily unavailable. Please try again shortly.',
  }
  return new InterviewApiError(messages[status] ?? 'Interview questions could not be generated. Please try again.', status)
}

/** Send the original active analysis inputs using the backend's multipart field names. */
export async function generateInterviewQuestions(
  request: InterviewGenerationRequest,
  signal?: AbortSignal,
): Promise<InterviewResponse> {
  const formData = new FormData()
  formData.append('file', request.analysis.file)
  formData.append('job_description', request.analysis.job_description)
  if (request.analysis.job_title?.trim()) formData.append('job_title', request.analysis.job_title.trim())
  formData.append('difficulty', request.difficulty)
  formData.append('question_count', String(request.question_count))
  formData.append('include_answers', String(request.include_answers))
  formData.append('external_ai_consent', String(request.external_ai_consent ?? false))

  try {
    await getAuthenticationCsrfToken()
    const response = await apiClient.post<unknown>('api/v1/interviews/generate', formData, {
      signal,
      timeout: getInterviewTimeout(),
    })
    if (!isInterviewResponse(response.data)) {
      throw new InterviewApiError('The interview service returned an unexpected response. Please try again.')
    }
    return response.data
  } catch (error: unknown) {
    if (axios.isCancel(error)) throw error
    if (error instanceof InterviewApiError) throw error
    throw toInterviewError(error)
  }
}
