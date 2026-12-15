import axios from 'axios'

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000'
const DEFAULT_REQUEST_TIMEOUT_MS = 120_000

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
  headers: { Accept: 'application/json' },
})
