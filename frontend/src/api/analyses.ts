import axios from 'axios'
import { AuthenticationApiError, getAuthenticationCsrfToken } from './auth'
import { apiClient, apiGet, getRateLimitMessage } from './client'
import { isMatchResultData } from './matches'
import type { AnalysisHistoryPage, SavedAnalysisDetail } from '../types/savedAnalysis'
import type { MatchResultData } from '../types/match'

export class AnalysisHistoryApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'AnalysisHistoryApiError'
    this.status = status
  }
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function mapError(error: unknown, action: 'history' | 'delete' = 'history'): AnalysisHistoryApiError {
  if (error instanceof AuthenticationApiError) {
    return new AnalysisHistoryApiError(error.message, error.status)
  }
  if (!axios.isAxiosError(error)) {
    return new AnalysisHistoryApiError(action === 'delete'
      ? 'Deletion could not be confirmed. Refresh your history before trying again.'
      : 'Analysis history could not be loaded. Please try again.')
  }
  if (!error.response) {
    return new AnalysisHistoryApiError(action === 'delete'
      ? 'Deletion could not be confirmed. Refresh your history before trying again.'
      : 'Could not reach the analysis history service. Check your connection and try again.')
  }
  const status = error.response.status
  if (status === 401) return new AnalysisHistoryApiError('Your session has ended. Sign in again to continue.', status)
  if (status === 403) return new AnalysisHistoryApiError('This action could not pass the security check. Refresh and try again.', status)
  if (status === 404) return new AnalysisHistoryApiError('This saved analysis is no longer available. Refresh your history.', status)
  if (status === 422) return new AnalysisHistoryApiError('The requested history page or analysis identifier is invalid.', status)
  if (status === 429) return new AnalysisHistoryApiError(getRateLimitMessage(error.response.headers['retry-after']), status)
  if (status === 503) return new AnalysisHistoryApiError(action === 'delete'
    ? 'The analysis service could not complete the deletion. Refresh your history and try again.'
    : 'Analysis history is temporarily unavailable. Please try again shortly.', status)
  return new AnalysisHistoryApiError('Analysis history could not be loaded. Please try again later.', status)
}

function parseHistory(value: unknown): AnalysisHistoryPage {
  if (!record(value) || !Array.isArray(value.items)) throw new AnalysisHistoryApiError('The history service returned an unexpected response.')
  const numberFields = ['page', 'page_size', 'total_items', 'total_pages']
  if (!numberFields.every((field) => typeof value[field] === 'number' && Number.isFinite(value[field]))) {
    throw new AnalysisHistoryApiError('The history service returned an unexpected response.')
  }
  if (typeof value.has_next !== 'boolean' || typeof value.has_previous !== 'boolean') {
    throw new AnalysisHistoryApiError('The history service returned an unexpected response.')
  }
  const items = value.items.map((item): AnalysisHistoryPage['items'][number] => {
    if (!record(item)
      || typeof item.id !== 'string'
      || !(item.job_title === null || typeof item.job_title === 'string')
      || !(item.overall_match_score === null || typeof item.overall_match_score === 'number')
      || !(item.required_skill_coverage === null || typeof item.required_skill_coverage === 'number')
      || !(item.preferred_skill_coverage === null || typeof item.preferred_skill_coverage === 'number')
      || typeof item.created_at !== 'string') {
      throw new AnalysisHistoryApiError('The history service returned an unexpected response.')
    }
    return {
      id: item.id,
      job_title: item.job_title,
      overall_match_score: item.overall_match_score,
      required_skill_coverage: item.required_skill_coverage,
      preferred_skill_coverage: item.preferred_skill_coverage,
      created_at: item.created_at,
    }
  })
  return {
    items,
    page: value.page as number,
    page_size: value.page_size as number,
    total_items: value.total_items as number,
    total_pages: value.total_pages as number,
    has_next: value.has_next,
    has_previous: value.has_previous,
  }
}

function parseDetail(value: unknown): SavedAnalysisDetail {
  if (!record(value)) {
    throw new AnalysisHistoryApiError('The saved analysis could not be displayed because its response was incomplete.')
  }
  const id = value.id
  const createdAt = value.created_at
  const snapshotVersion = value.snapshot_version
  if (typeof id !== 'string' || typeof createdAt !== 'string' || typeof snapshotVersion !== 'number' || !isMatchResultData(value)) {
    throw new AnalysisHistoryApiError('The saved analysis could not be displayed because its response was incomplete.')
  }
  // The detail schema is an explicit backend allowlist. Project only its public
  // result fields; never retain arbitrary response keys in UI state.
  const resultFields: (keyof MatchResultData)[] = [
    'job_title', 'overall_score', 'score_status', 'scoring_version', 'candidate_skills',
    'required_skills', 'preferred_skills', 'unclassified_skills', 'matched_required_skills',
    'missing_required_skills', 'matched_preferred_skills', 'missing_preferred_skills',
    'matched_unclassified_skills', 'missing_unclassified_skills', 'additional_candidate_skills',
    'total_matched_unique_skills', 'required_skill_coverage', 'preferred_skill_coverage',
    'semantic_similarity', 'semantic_component', 'effective_weights', 'weighted_contributions',
    'experience', 'embedding', 'warnings', 'disclaimer', 'skill_gap_analysis',
  ]
  const result = Object.fromEntries(resultFields.map((field) => [field, value[field]]))
  return { ...result, id, created_at: createdAt, snapshot_version: snapshotVersion } as SavedAnalysisDetail
}

export async function fetchAnalysisHistory(page: number, pageSize: number, signal?: AbortSignal): Promise<AnalysisHistoryPage> {
  try {
    const response = await apiGet<unknown>('api/v1/analyses', { params: { page, page_size: pageSize }, signal })
    return parseHistory(response.data)
  } catch (error: unknown) {
    if (error instanceof AnalysisHistoryApiError) throw error
    throw mapError(error, 'history')
  }
}

export async function fetchSavedAnalysis(analysisId: string, signal?: AbortSignal): Promise<SavedAnalysisDetail> {
  try {
    const response = await apiGet<unknown>(`api/v1/analyses/${encodeURIComponent(analysisId)}`, { signal })
    return parseDetail(response.data)
  } catch (error: unknown) {
    if (error instanceof AnalysisHistoryApiError) throw error
    throw mapError(error)
  }
}

export async function deleteSavedAnalysis(analysisId: string): Promise<void> {
  try {
    await getAuthenticationCsrfToken()
    await apiClient.delete(`api/v1/analyses/${encodeURIComponent(analysisId)}`)
  } catch (error: unknown) {
    if (error instanceof AnalysisHistoryApiError) throw error
    throw mapError(error, 'delete')
  }
}
