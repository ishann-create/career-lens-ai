import type { z } from 'zod'
import { loginSchema, registrationSchema } from '../lib/authValidation'

export type LoginFormValues = z.input<typeof loginSchema>
export type RegistrationFormValues = z.input<typeof registrationSchema>

/** Public fields returned by the authentication API; no credential fields. */
export interface AuthenticatedUser {
  id: string
  full_name: string
  email: string
  created_at: string
}

export interface RegistrationRequest {
  full_name: string
  email: string
  password: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface CsrfTokenResponse {
  csrf_token: string
}

export type AuthenticationStatus =
  | 'checking'
  | 'authenticated'
  | 'unauthenticated'
  | 'unavailable'

export type AuthenticationOperation = 'idle' | 'login' | 'register' | 'logout'

export type AuthenticationErrorKind =
  | 'invalid_credentials'
  | 'csrf'
  | 'duplicate_account'
  | 'validation'
  | 'rate_limited'
  | 'unavailable'
  | 'unexpected'
  | 'superseded'

export interface AuthenticationError {
  message: string
  status: number | null
  kind: AuthenticationErrorKind
}

export interface AuthenticationState {
  user: AuthenticatedUser | null
  status: AuthenticationStatus
  operation: AuthenticationOperation
  error: string | null
}
