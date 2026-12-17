import axios from 'axios'

const DEFAULT_API_BASE_URL = 'http://localhost:8000'
const DEFAULT_REQUEST_TIMEOUT_MS = 120_000
const CSRF_HEADER_NAME = import.meta.env.VITE_CSRF_HEADER_NAME?.trim() || 'X-CSRF-Token'

let inMemoryCsrfToken: string | null = null

/** Keep the CSRF token in memory only; never persist it in browser storage. */
export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token
}

/** Build a readable 429 message without trusting malformed Retry-After data. */
export function getRateLimitMessage(retryAfter: unknown): string {
  if (typeof retryAfter !== 'string' && typeof retryAfter !== 'number') {
    return 'Too many requests. Please try again later.'
  }

  const seconds = Number(retryAfter)
  if (!Number.isSafeInteger(seconds) || seconds <= 0) {
    return 'Too many requests. Please try again later.'
  }
  const boundedSeconds = Math.min(seconds, 86_400)
  const unit = boundedSeconds === 1 ? 'second' : 'seconds'
  return `Too many requests. Please try again in ${boundedSeconds} ${unit}.`
}

function getApiBaseUrl(): string {
  const configuredUrl = import.meta.env.VITE_API_BASE_URL?.trim() || DEFAULT_API_BASE_URL
  let parsedUrl: URL

  try {
    parsedUrl = new URL(configuredUrl)
  } catch {
    throw new Error('VITE_API_BASE_URL must be a valid absolute HTTP or HTTPS URL.')
  }

  if (!['http:', 'https:'].includes(parsedUrl.protocol) || parsedUrl.username || parsedUrl.password || parsedUrl.search || parsedUrl.hash) {
    throw new Error('VITE_API_BASE_URL must be an HTTP or HTTPS URL without credentials, query parameters, or a fragment.')
  }

  return parsedUrl.toString().replace(/\/+$/, '')
}

function getRequestTimeout(): number {
  const configuredTimeout = import.meta.env.VITE_API_TIMEOUT_MS?.trim()
  if (!configuredTimeout) return DEFAULT_REQUEST_TIMEOUT_MS

  const timeout = Number(configuredTimeout)
  if (!Number.isFinite(timeout) || timeout <= 0) {
    throw new Error('VITE_API_TIMEOUT_MS must be a positive number of milliseconds.')
  }
  return timeout
}

export const apiClient = axios.create({
  baseURL: getApiBaseUrl(),
  timeout: getRequestTimeout(),
  withCredentials: true,
  headers: { Accept: 'application/json' },
})

apiClient.interceptors.request.use((config) => {
  const method = config.method?.toLowerCase()
  if (inMemoryCsrfToken && ['post', 'put', 'patch', 'delete'].includes(method ?? '')) {
    config.headers.set(CSRF_HEADER_NAME, inMemoryCsrfToken)
  }
  return config
})
