import axios from 'axios'
import { getAuthenticationCsrfToken } from './auth'
import { apiClient, apiGet, getRateLimitMessage } from './client'

export interface SavedRecommendation {
  id: string
  analysis_id: string
  source: 'ollama' | 'groq' | 'rule_based_fallback'
  model: string | null
  content_version: number
  created_at: string
  recommendations: {
    available: boolean
    source: 'ollama' | 'groq' | 'rule_based_fallback'
    model: string
    career_assessment: string
    resume_improvements: { suggestion: string; rationale: string }[]
    learning_roadmap: { skill: string; priority: 'high' | 'medium'; requirement_type: 'required' | 'preferred'; reason: string; suggested_foundations: string[]; action: string }[]
    project_ideas: { title: string; description: string; skills: string[] }[]
    generation_time_seconds: number | null
    validation_status: string
  }
  warnings: string[]
}

export interface PersistentInterviewSession {
  id: string
  analysis_id: string
  difficulty: 'beginner' | 'intermediate' | 'advanced'
  question_count: number
  generated_question_count: number
  include_answers: boolean
  source: 'ollama' | 'groq' | 'rule_based_fallback'
  model: string | null
  status: 'in_progress' | 'completed' | 'abandoned'
  current_position: number
  generation_time_seconds: number | null
  sample_answer_status: string | null
  warnings: string[]
  created_at: string
  updated_at: string
  completed_at: string | null
  questions: {
    id: string
    position: number
    category: string
    skill: string | null
    skill_status: string
    difficulty: 'beginner' | 'intermediate' | 'advanced'
    question: string
    hint: string | null
    sample_answer: string | null
    answer: { answer_text: string | null; is_practiced: boolean; hint_viewed: boolean; sample_answer_viewed: boolean; updated_at: string | null }
  }[]
}

export interface RecentPreparation {
  recent_recommendations: SavedRecommendation[]
  incomplete_interviews: PersistentInterviewSession[]
  recent_interviews: PersistentInterviewSession[]
}

export interface RecentPreparation {
  recent_recommendations: SavedRecommendation[]
  incomplete_interviews: PersistentInterviewSession[]
}

export class SavedGuidanceError extends Error {
  readonly status: number | null
  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'SavedGuidanceError'
    this.status = status
  }
}

function errorMessage(error: unknown): SavedGuidanceError {
  if (!axios.isAxiosError(error)) return new SavedGuidanceError('Saved preparation could not be loaded. Please try again.')
  const status = error.response?.status ?? null
  if (status === 401) return new SavedGuidanceError('Your session has ended. Sign in again.', status)
  if (status === 403) return new SavedGuidanceError('The security check could not be verified. Refresh and try again.', status)
  if (status === 404) return new SavedGuidanceError('This saved item is no longer available.', status)
  if (status === 409) return new SavedGuidanceError('This saved report cannot support this operation.', status)
  if (status === 429) return new SavedGuidanceError(getRateLimitMessage(error.response?.headers['retry-after']), status)
  if (status === 503) return new SavedGuidanceError('Saved preparation is temporarily unavailable.', status)
  return new SavedGuidanceError('Saved preparation could not be completed. Please try again.', status)
}

async function mutation<T>(method: 'post' | 'patch' | 'delete', path: string, data?: unknown, signal?: AbortSignal): Promise<T> {
  try {
    await getAuthenticationCsrfToken()
    const response = await apiClient.request<T>({ method, url: path, data, signal })
    return response.data
  } catch (error: unknown) {
    throw errorMessage(error)
  }
}

export async function listSavedRecommendations(analysisId: string, signal?: AbortSignal): Promise<SavedRecommendation[]> {
  try { return (await apiGet<{ items: SavedRecommendation[] }>(`api/v1/analyses/${encodeURIComponent(analysisId)}/recommendations`, { signal })).data.items }
  catch (error: unknown) { throw errorMessage(error) }
}

export async function fetchRecentPreparation(signal?: AbortSignal): Promise<RecentPreparation> {
  try { return (await apiGet<RecentPreparation>('api/v1/preparation/recent', { signal })).data }
  catch (error: unknown) { throw errorMessage(error) }
}

export async function generateSavedRecommendations(analysisId: string, signal?: AbortSignal, externalAiConsent = false): Promise<SavedRecommendation> {
  return mutation('post', `api/v1/analyses/${encodeURIComponent(analysisId)}/recommendations`, { external_ai_consent: externalAiConsent }, signal)
}

export async function deleteSavedRecommendation(id: string): Promise<void> {
  await mutation('delete', `api/v1/recommendations/${encodeURIComponent(id)}`)
}

export async function listSavedInterviews(analysisId: string, signal?: AbortSignal): Promise<PersistentInterviewSession[]> {
  try { return (await apiGet<{ items: PersistentInterviewSession[] }>(`api/v1/analyses/${encodeURIComponent(analysisId)}/interview-sessions`, { signal })).data.items }
  catch (error: unknown) { throw errorMessage(error) }
}

export async function createSavedInterview(analysisId: string, input: { difficulty: string; question_count: number; include_answers: boolean; external_ai_consent?: boolean }, signal?: AbortSignal): Promise<PersistentInterviewSession> {
  return mutation('post', `api/v1/analyses/${encodeURIComponent(analysisId)}/interview-sessions`, input, signal)
}

export async function fetchPersistentInterview(id: string, signal?: AbortSignal): Promise<PersistentInterviewSession> {
  try { return (await apiGet<PersistentInterviewSession>(`api/v1/interview-sessions/${encodeURIComponent(id)}`, { signal })).data }
  catch (error: unknown) { throw errorMessage(error) }
}

export async function updatePersistentAnswer(sessionId: string, questionId: string, input: { answer_text?: string; is_practiced?: boolean; hint_viewed?: boolean; sample_answer_viewed?: boolean }): Promise<PersistentInterviewSession> {
  return mutation('patch', `api/v1/interview-sessions/${encodeURIComponent(sessionId)}/questions/${encodeURIComponent(questionId)}`, input)
}

export async function changePersistentInterviewStatus(sessionId: string, action: 'complete' | 'resume'): Promise<PersistentInterviewSession> {
  return mutation('post', `api/v1/interview-sessions/${encodeURIComponent(sessionId)}/${action}`)
}

export async function deletePersistentInterview(sessionId: string): Promise<void> {
  await mutation('delete', `api/v1/interview-sessions/${encodeURIComponent(sessionId)}`)
}
