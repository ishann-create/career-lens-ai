import axios from 'axios'
import type { AxiosRequestConfig, AxiosResponse } from 'axios'

const DEVELOPMENT_API_BASE_URL = 'http://localhost:8000'
const DEFAULT_REQUEST_TIMEOUT_MS = 120_000
const CSRF_HEADER_NAME = import.meta.env.VITE_CSRF_HEADER_NAME?.trim() || 'X-CSRF-Token'
const LOCAL_LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1'])

let inMemoryCsrfToken: string | null = null
let sessionExpiredHandler: (() => void) | null = null
let csrfRejectedHandler: (() => void) | null = null
const pendingGetRequests = new Map<string, Promise<AxiosResponse<unknown>>>()
const requestCooldowns = new Map<string, number>()

function retryAfterMilliseconds(value: unknown): number {
  if (typeof value === 'number' || (typeof value === 'string' && /^\d+$/.test(value.trim()))) {
    const seconds = Number(value)
    return Number.isSafeInteger(seconds) && seconds > 0 ? Math.min(seconds, 86_400) * 1000 : 0
  }
  if (typeof value === 'string') {
    const time = Date.parse(value)
    return Number.isFinite(time) ? Math.max(0, Math.min(time - Date.now(), 86_400_000)) : 0
  }
  return 0
}

/** Share identical in-flight reads (including Strict Mode's development remount). */
export function apiGet<T>(url: string, config: AxiosRequestConfig = {}): Promise<AxiosResponse<T>> {
  const requestKey = `${inMemoryCsrfToken ?? 'anonymous'}:${apiClient.getUri({ ...config, method: 'get', url })}`
  const existing = pendingGetRequests.get(requestKey)
  if (existing) return existing as Promise<AxiosResponse<T>>

  // Effect callers still use AbortSignal to ignore stale results. The shared
  // transport is intentionally not tied to one component's cleanup signal.
  const sharedConfig = { ...config }
  delete sharedConfig.signal
  const request = apiClient.get<T>(url, sharedConfig)
  pendingGetRequests.set(requestKey, request as Promise<AxiosResponse<unknown>>)
  void request.finally(() => {
    if (pendingGetRequests.get(requestKey) === request) pendingGetRequests.delete(requestKey)
  }).catch(() => undefined)
  return request
}

/** Register the UI cleanup callback used when a protected API returns 401. */
export function setSessionExpiredHandler(handler: (() => void) | null): () => void {
  sessionExpiredHandler = handler
  return () => {
    if (sessionExpiredHandler === handler) sessionExpiredHandler = null
  }
}

/** Register cleanup for a rejected CSRF token; callers must retry manually. */
export function setCsrfRejectedHandler(handler: (() => void) | null): () => void {
  csrfRejectedHandler = handler
  return () => {
    if (csrfRejectedHandler === handler) csrfRejectedHandler = null
  }
}

/** Keep the CSRF token in memory only; never persist it in browser storage. */
export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token
}

/** Build a readable 429 message without trusting malformed Retry-After data. */
export function getRateLimitMessage(retryAfter: unknown): string {
  if (typeof retryAfter !== 'string' && typeof retryAfter !== 'number') {
    return 'Too many requests. Please try again later.'
  }

  const milliseconds = retryAfterMilliseconds(retryAfter)
  if (milliseconds <= 0) {
    return 'Too many requests. Please try again later.'
  }
  const boundedSeconds = Math.max(1, Math.ceil(milliseconds / 1000))
  const unit = boundedSeconds === 1 ? 'second' : 'seconds'
  return `Too many requests. Please try again in ${boundedSeconds} ${unit}.`
}

function getApiBaseUrl(): string {
  const explicitUrl = import.meta.env.VITE_API_BASE_URL?.trim()
  let configuredUrl = explicitUrl
  if (!configuredUrl && import.meta.env.PROD) {
    if (typeof window === 'undefined') {
      throw new Error('A browser origin is required to configure the production API base URL.')
    }
    configuredUrl = window.location.origin
  }
  configuredUrl ||= DEVELOPMENT_API_BASE_URL
  let parsedUrl: URL

  try {
    parsedUrl = new URL(configuredUrl)
  } catch {
    throw new Error('VITE_API_BASE_URL must be a valid absolute HTTP or HTTPS URL.')
  }

  if (!['http:', 'https:'].includes(parsedUrl.protocol) || parsedUrl.username || parsedUrl.password || parsedUrl.search || parsedUrl.hash) {
    throw new Error('VITE_API_BASE_URL must be an HTTP or HTTPS URL without credentials, query parameters, or a fragment.')
  }

  if (parsedUrl.pathname !== '/' && parsedUrl.pathname !== '') {
    throw new Error('VITE_API_BASE_URL must contain only an origin; API paths already include /api.')
  }

  if (
    import.meta.env.PROD
    && LOCAL_LOOPBACK_HOSTS.has(parsedUrl.hostname.toLowerCase())
  ) {
    throw new Error('Production VITE_API_BASE_URL cannot target a localhost address.')
  }

  // Host-only SameSite=Lax cookies are not sent cross-site on browser XHRs.
  // Treat the two configured local loopback aliases as one development host
  // and use the page's alias so CSRF and session cookies stay same-site.
  if (
    typeof window !== 'undefined'
    && LOCAL_LOOPBACK_HOSTS.has(window.location.hostname.toLowerCase())
    && LOCAL_LOOPBACK_HOSTS.has(parsedUrl.hostname.toLowerCase())
  ) {
    parsedUrl.hostname = window.location.hostname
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
  const key = `${inMemoryCsrfToken ?? 'anonymous'}:${config.method?.toLowerCase() ?? 'get'}:${apiClient.getUri(config)}`
  const cooldownUntil = requestCooldowns.get(key)
  if (cooldownUntil && cooldownUntil > Date.now()) {
    const retryAfter = Math.max(1, Math.ceil((cooldownUntil - Date.now()) / 1000))
    throw new axios.AxiosError('Request is cooling down after rate limiting.', 'ERR_RATE_LIMIT_COOLDOWN', config, undefined, {
      status: 429,
      statusText: 'Too Many Requests',
      headers: { 'retry-after': String(retryAfter) },
      config,
      data: { detail: 'Too many requests. Please try again later.' },
    })
  }
  if (cooldownUntil) requestCooldowns.delete(key)
  const method = config.method?.toLowerCase()
  if (inMemoryCsrfToken && ['post', 'put', 'patch', 'delete'].includes(method ?? '')) {
    config.headers.set(CSRF_HEADER_NAME, inMemoryCsrfToken)
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.code !== 'ERR_RATE_LIMIT_COOLDOWN' && error.response?.status === 429 && error.config) {
      const duration = retryAfterMilliseconds(error.response.headers['retry-after'])
      if (duration > 0) {
        const now = Date.now()
        for (const [key, expiresAt] of requestCooldowns) {
          if (expiresAt <= now) requestCooldowns.delete(key)
        }
        if (requestCooldowns.size >= 200) requestCooldowns.clear()
        requestCooldowns.set(
          `${inMemoryCsrfToken ?? 'anonymous'}:${error.config.method?.toLowerCase() ?? 'get'}:${apiClient.getUri(error.config)}`,
          now + duration,
        )
      }
    }
    if (
      axios.isAxiosError(error)
      && error.response?.status === 403
      && typeof error.response.data === 'object'
      && error.response.data !== null
      && 'detail' in error.response.data
      && error.response.data.detail === 'CSRF validation failed.'
    ) {
      csrfRejectedHandler?.()
    }
    if (
      axios.isAxiosError(error)
      && error.response?.status === 401
      && /(?:^|\/)api\/v1\/(resumes|matches|jobs|embeddings|interviews|recommendations)(\/|$)/.test(error.config?.url ?? '')
    ) {
      sessionExpiredHandler?.()
    }
    return Promise.reject(error)
  },
)
