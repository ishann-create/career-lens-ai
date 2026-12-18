import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  AuthenticationApiError,
  clearAuthenticationCsrfToken,
  fetchCurrentUser,
  getAuthenticationCsrfToken,
  invalidateCurrentUserRequest,
  loginAccount,
  logoutAccount,
  mapAuthenticationError,
  registerAccount,
} from '../api/auth'
import { setCsrfRejectedHandler, setSessionExpiredHandler } from '../api/client'
import type {
  AuthenticatedUser,
  AuthenticationOperation,
  AuthenticationStatus,
  LoginRequest,
  RegistrationRequest,
} from '../types/auth'
import { useAnalysis } from './useAnalysis'
import { AuthContext } from './authContextTypes'

interface AuthProviderProps {
  children: ReactNode
}

export function AuthProvider({ children }: AuthProviderProps) {
  const { clearAnalysis } = useAnalysis()
  const [user, setUser] = useState<AuthenticatedUser | null>(null)
  const [status, setStatus] = useState<AuthenticationStatus>('checking')
  const [operation, setOperation] = useState<AuthenticationOperation>('idle')
  const [error, setError] = useState<string | null>(null)
  const userRef = useRef<AuthenticatedUser | null>(null)
  const mountedRef = useRef(true)
  const authGeneration = useRef(0)
  const refreshGeneration = useRef(0)
  const mutationGeneration = useRef(0)
  const activeMutation = useRef(false)

  const updateUser = useCallback((nextUser: AuthenticatedUser | null) => {
    userRef.current = nextUser
    setUser(nextUser)
  }, [])

  const beginMutation = useCallback((nextOperation: AuthenticationOperation) => {
    if (activeMutation.current) {
      throw new AuthenticationApiError(
        'Another account request is still in progress. Please wait and try again.',
        'unexpected',
      )
    }
    activeMutation.current = true
    const generation = ++mutationGeneration.current
    if (mountedRef.current) {
      setOperation(nextOperation)
      setError(null)
    }
    return generation
  }, [])

  const finishMutation = useCallback((generation: number) => {
    if (mutationGeneration.current !== generation) return
    activeMutation.current = false
    if (mountedRef.current) setOperation('idle')
  }, [])

  const refreshCurrentUser = useCallback(async () => {
    const refreshId = ++refreshGeneration.current
    const authId = authGeneration.current
    if (mountedRef.current) setStatus('checking')

    try {
      const currentUser = await fetchCurrentUser()
      if (
        !mountedRef.current
        || refreshId !== refreshGeneration.current
        || authId !== authGeneration.current
      ) return

      if (userRef.current?.id !== currentUser.id) {
        clearAnalysis()
        clearAuthenticationCsrfToken()
      }
      updateUser(currentUser)
      setError(null)
      try {
        await getAuthenticationCsrfToken()
      } catch {
        if (
          mountedRef.current
          && refreshId === refreshGeneration.current
          && authId === authGeneration.current
        ) {
          setError('You are signed in, but security checks could not be refreshed. Retry your next action.')
        }
      }
      if (
        mountedRef.current
        && refreshId === refreshGeneration.current
        && authId === authGeneration.current
      ) setStatus('authenticated')
    } catch (requestError: unknown) {
      const authError = mapAuthenticationError(requestError)
      if (
        !mountedRef.current
        || refreshId !== refreshGeneration.current
        || authId !== authGeneration.current
      ) return

      if (authError.status === 401) {
        clearAuthenticationCsrfToken()
        if (userRef.current) clearAnalysis()
        updateUser(null)
        setStatus('unauthenticated')
        setError(null)
        return
      }

      setStatus('unavailable')
      setError(authError.message)
    }
  }, [clearAnalysis, updateUser])

  const handleSessionExpired = useCallback(() => {
    authGeneration.current += 1
    refreshGeneration.current += 1
    mutationGeneration.current += 1
    activeMutation.current = false
    invalidateCurrentUserRequest()
    clearAuthenticationCsrfToken()
    clearAnalysis()
    updateUser(null)
    setStatus('unauthenticated')
    setError('Your session expired. Sign in again to continue.')
  }, [clearAnalysis, updateUser])

  const handleCsrfRejected = useCallback(() => {
    clearAuthenticationCsrfToken()
  }, [])

  const login = useCallback(async (request: LoginRequest) => {
    const mutationId = beginMutation('login')
    const authId = ++authGeneration.current
    const sessionWasStillChecking = status === 'checking'
    try {
      // Start with a fresh anonymous token, then rotate again after login.
      invalidateCurrentUserRequest()
      clearAuthenticationCsrfToken()
      const signedInUser = await loginAccount(request)
      if (!mountedRef.current || authId !== authGeneration.current) {
        throw new AuthenticationApiError(
          'This sign-in request is no longer active. Please try again.',
          'superseded',
        )
      }

      if (userRef.current?.id !== signedInUser.id) clearAnalysis()
      updateUser(signedInUser)
      setStatus('authenticated')
      setError(null)

      try {
        // The backend now signs CSRF tokens for this authenticated session.
        await getAuthenticationCsrfToken()
      } catch {
        if (mountedRef.current && authId === authGeneration.current) {
          setError('You are signed in, but security checks could not be refreshed. Retry your next action.')
        }
      }
    } catch (requestError: unknown) {
      const authError = mapAuthenticationError(requestError)
      if (mountedRef.current && authId === authGeneration.current) {
        setError(authError.message)
        if (sessionWasStillChecking) void refreshCurrentUser()
      }
      throw authError
    } finally {
      finishMutation(mutationId)
    }
  }, [beginMutation, clearAnalysis, finishMutation, refreshCurrentUser, status, updateUser])

  const register = useCallback(async (request: RegistrationRequest) => {
    const mutationId = beginMutation('register')
    try {
      return await registerAccount(request)
    } catch (requestError: unknown) {
      const authError = mapAuthenticationError(requestError)
      if (mountedRef.current) setError(authError.message)
      throw authError
    } finally {
      finishMutation(mutationId)
    }
  }, [beginMutation, finishMutation])

  const logout = useCallback(async () => {
    const mutationId = beginMutation('logout')
    const authId = ++authGeneration.current
    try {
      invalidateCurrentUserRequest()
      await logoutAccount()
      if (!mountedRef.current || authId !== authGeneration.current) {
        throw new AuthenticationApiError(
          'Sign-out could not be confirmed. Please try again.',
          'superseded',
        )
      }

      clearAnalysis()
      clearAuthenticationCsrfToken()
      updateUser(null)
      setStatus('unauthenticated')
      setError(null)
    } catch (requestError: unknown) {
      const authError = mapAuthenticationError(requestError)
      if (mountedRef.current && authId === authGeneration.current) setError(authError.message)
      throw authError
    } finally {
      finishMutation(mutationId)
    }
  }, [beginMutation, clearAnalysis, finishMutation, updateUser])

  const clearError = useCallback(() => setError(null), [])

  useEffect(() => {
    mountedRef.current = true
    void Promise.resolve().then(refreshCurrentUser)
    return () => {
      mountedRef.current = false
    }
  }, [refreshCurrentUser])

  useEffect(() => {
    let wasHidden = document.visibilityState === 'hidden'
    function handleVisibilityChange() {
      if (document.visibilityState === 'hidden') {
        wasHidden = true
        return
      }
      if (!wasHidden) return
      wasHidden = false
      void refreshCurrentUser()
    }

    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => document.removeEventListener('visibilitychange', handleVisibilityChange)
  }, [refreshCurrentUser])

  useEffect(
    () => setSessionExpiredHandler(handleSessionExpired),
    [handleSessionExpired],
  )

  useEffect(
    () => setCsrfRejectedHandler(handleCsrfRejected),
    [handleCsrfRejected],
  )

  return (
    <AuthContext.Provider
      value={{
        user,
        status,
        operation,
        error,
        isAuthenticated: status === 'authenticated' && user !== null,
        isLoading: status === 'checking',
        login,
        register,
        logout,
        refreshCurrentUser,
        clearError,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}
