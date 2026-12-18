import { createContext } from 'react'
import type {
  AuthenticatedUser,
  AuthenticationOperation,
  AuthenticationStatus,
  LoginRequest,
  RegistrationRequest,
} from '../types/auth'

export interface AuthContextValue {
  user: AuthenticatedUser | null
  status: AuthenticationStatus
  operation: AuthenticationOperation
  error: string | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (request: LoginRequest) => Promise<void>
  register: (request: RegistrationRequest) => Promise<AuthenticatedUser>
  logout: () => Promise<void>
  refreshCurrentUser: () => Promise<void>
  clearError: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)
