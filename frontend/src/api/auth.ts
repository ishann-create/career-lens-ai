import axios from 'axios'
import type {
  AuthenticatedUser,
  AuthenticationError,
  AuthenticationErrorKind,
  CsrfTokenResponse,
  LoginRequest,
  RegistrationRequest,
} from '../types/auth'
import { apiClient, getRateLimitMessage, setCsrfToken } from './client'

const AUTH_PATH = 'api/v1/auth'

export class AuthenticationApiError extends Error implements AuthenticationError {
  readonly status: number | null
  readonly kind: AuthenticationErrorKind

  constructor(message: string, kind: AuthenticationErrorKind, status: number | null = null) {
    super(message)
    this.name = 'AuthenticationApiError'
    this.kind = kind
    this.status = status
  }
}

let csrfGeneration = 0
let csrfRequest: { generation: number; promise: Promise<string> } | null = null
let csrfTokenCache: { generation: number; token: string; expiresAt: number } | null = null
let currentUserRequest: Promise<AuthenticatedUser> | null = null

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function parseUser(value: unknown): AuthenticatedUser {
  if (
    !isRecord(value)
    || typeof value.id !== 'string'
    || typeof value.full_name !== 'string'
    || typeof value.email !== 'string'
    || typeof value.created_at !== 'string'
  ) {
    throw new AuthenticationApiError(
      'The authentication service returned an unexpected response.',
      'unexpected',
    )
  }

  // Project only the public API fields so extra server fields are never exposed.
  return {
    id: value.id,
    full_name: value.full_name,
    email: value.email,
    created_at: value.created_at,
  }
}

function mapAuthenticationError(error: unknown): AuthenticationApiError {
  if (error instanceof AuthenticationApiError) return error
  if (!axios.isAxiosError(error)) {
    return new AuthenticationApiError(
      'Authentication could not be completed. Please try again.',
      'unexpected',
    )
  }

  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new AuthenticationApiError(
      'The authentication service took too long to respond. Please try again.',
      'unavailable',
    )
  }
  if (!error.response) {
    return new AuthenticationApiError(
      'Could not reach the authentication service. Check that the backend is running.',
      'unavailable',
    )
  }

  const status = error.response.status
  if (status === 401) {
    return new AuthenticationApiError('Invalid email or password.', 'invalid_credentials', status)
  }
  if (status === 403) {
    const responseData: unknown = error.response.data
    const isCsrfRejection = isRecord(responseData)
      && responseData.detail === 'CSRF validation failed.'
    if (!isCsrfRejection) {
      return new AuthenticationApiError(
        'This request was not permitted. Refresh the page and try again.',
        'unexpected',
        status,
      )
    }
    return new AuthenticationApiError(
      'The security check could not be verified. Refresh the page and try again.',
      'csrf',
      status,
    )
  }
  if (status === 409) {
    return new AuthenticationApiError(
      'An account with this email already exists. Try signing in instead.',
      'duplicate_account',
      status,
    )
  }
  if (status === 422 || status === 400) {
    return new AuthenticationApiError(
      'Please review the information and try again.',
      'validation',
      status,
    )
  }
  if (status === 429) {
    return new AuthenticationApiError(
      getRateLimitMessage(error.response.headers['retry-after']),
      'rate_limited',
      status,
    )
  }
  if (status === 500 || status === 503) {
    return new AuthenticationApiError(
      'The authentication service is temporarily unavailable. Please try again.',
      'unavailable',
      status,
    )
  }
  return new AuthenticationApiError(
    'Authentication could not be completed. Please try again.',
    'unexpected',
    status,
  )
}

/** Invalidate the in-memory token and make any older response stale. */
export function clearAuthenticationCsrfToken(): void {
  csrfGeneration += 1
  csrfRequest = null
  csrfTokenCache = null
  setCsrfToken(null)
}

/** Prevent a previous session lookup from being reused across auth changes. */
export function invalidateCurrentUserRequest(): void {
  currentUserRequest = null
}

/** Fetch or reuse one current CSRF token without storing it in browser storage. */
export function getAuthenticationCsrfToken(): Promise<string> {
  const generation = csrfGeneration
  if (
    csrfTokenCache?.generation === generation
    && csrfTokenCache.expiresAt > Math.floor(Date.now() / 1000) + 30
  ) {
    return Promise.resolve(csrfTokenCache.token)
  }
  csrfTokenCache = null
  if (csrfRequest?.generation === generation) return csrfRequest.promise

  const promise = apiClient
    .get<CsrfTokenResponse>(`${AUTH_PATH}/csrf`)
    .then((response) => {
      if (!isRecord(response.data) || typeof response.data.csrf_token !== 'string') {
        throw new AuthenticationApiError(
          'The security service returned an unexpected response.',
          'unexpected',
        )
      }
      const token = response.data.csrf_token
      if (generation === csrfGeneration) {
        const expiresAt = Number(token.split('.')[2])
        csrfTokenCache = {
          generation,
          token,
          expiresAt: Number.isFinite(expiresAt) ? expiresAt : 0,
        }
        setCsrfToken(token)
      }
      return token
    })
    .catch((error: unknown) => {
      throw mapAuthenticationError(error)
    })
    .finally(() => {
      if (csrfRequest?.promise === promise) csrfRequest = null
    })

  csrfRequest = { generation, promise }
  return promise
}

async function postWithCsrf<T>(path: string, body?: unknown): Promise<T> {
  await getAuthenticationCsrfToken()
  try {
    const response = await apiClient.post<T>(`${AUTH_PATH}/${path}`, body)
    return response.data
  } catch (error: unknown) {
    const mapped = mapAuthenticationError(error)
    if (mapped.kind === 'csrf') clearAuthenticationCsrfToken()
    throw mapped
  }
}

export async function registerAccount(request: RegistrationRequest): Promise<AuthenticatedUser> {
  try {
    const result = await postWithCsrf<unknown>('register', request)
    return parseUser(result)
  } catch (error: unknown) {
    throw mapAuthenticationError(error)
  }
}

export async function loginAccount(request: LoginRequest): Promise<AuthenticatedUser> {
  try {
    const result = await postWithCsrf<unknown>('login', request)
    // Login changes CSRF binding from anonymous to the newly issued session.
    clearAuthenticationCsrfToken()
    return parseUser(result)
  } catch (error: unknown) {
    const mapped = mapAuthenticationError(error)
    if (mapped.kind === 'csrf') clearAuthenticationCsrfToken()
    throw mapped
  }
}

export async function fetchCurrentUser(): Promise<AuthenticatedUser> {
  if (currentUserRequest) return currentUserRequest

  const promise = apiClient
    .get<unknown>(`${AUTH_PATH}/me`)
    .then((response) => parseUser(response.data))
    .catch((error: unknown) => {
      throw mapAuthenticationError(error)
    })
    .finally(() => {
      if (currentUserRequest === promise) currentUserRequest = null
    })
  currentUserRequest = promise
  return promise
}

export async function logoutAccount(): Promise<void> {
  try {
    await postWithCsrf<void>('logout')
    clearAuthenticationCsrfToken()
  } catch (error: unknown) {
    const mapped = mapAuthenticationError(error)
    if (mapped.kind === 'csrf') clearAuthenticationCsrfToken()
    throw mapped
  }
}

export { mapAuthenticationError }
