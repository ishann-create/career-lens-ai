import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AuthenticationApiError, getAuthenticationCsrfToken } from '../../api/auth'
import { useAuth } from '../../context/useAuth'
import { loginSchema } from '../../lib/authValidation'
import type { LoginFormValues } from '../../types/auth'
import { Button } from '../ui/Button'
import { Alert } from '../ui/Alert'
import { Input } from '../ui/Input'
import { PasswordInput } from './PasswordInput'

function SlowSignInNotice() {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setVisible(true), 4000)
    return () => window.clearTimeout(timer)
  }, [])

  return visible ? (
    <p role="status" className="text-sm text-secondary">
      Still signing in. The server may take about a minute to wake up after inactivity.
    </p>
  ) : null
}

export function LoginForm() {
  const [submitError, setSubmitError] = useState<string | null>(null)
  const { login, status, operation, error: authError, clearError } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    mode: 'onBlur',
    reValidateMode: 'onChange',
    shouldFocusError: true,
    defaultValues: { email: '', password: '' },
  })

  useEffect(() => {
    if (status !== 'unauthenticated') return
    // Login still requests a valid token if this prefetch fails or expires.
    void getAuthenticationCsrfToken().catch(() => undefined)
  }, [status])

  async function onValidSubmit(values: LoginFormValues) {
    setSubmitError(null)
    clearError()
    try {
      await login({ email: values.email, password: values.password })
      reset()
      const state = location.state
      const requestedPath = typeof state === 'object' && state !== null && 'from' in state && typeof state.from === 'string'
        ? state.from
        : null
      let safePath = '/dashboard'
      if (requestedPath?.startsWith('/') && !requestedPath.startsWith('//') && !requestedPath.includes('\\')) {
        try {
          const destination = new URL(requestedPath, window.location.origin)
          const protectedRoots = ['/dashboard', '/analyze', '/results', '/recommendations', '/interview', '/history']
          const isProtectedDestination = protectedRoots.some((root) => (
            destination.pathname === root || destination.pathname.startsWith(`${root}/`)
          ))
          if (destination.origin === window.location.origin && isProtectedDestination) {
            safePath = `${destination.pathname}${destination.search}${destination.hash}`
          }
        } catch {
          // An invalid router state falls back to the authenticated dashboard.
        }
      }
      navigate(safePath, { replace: true })
    } catch (error: unknown) {
      setSubmitError(error instanceof AuthenticationApiError
        ? error.message
        : 'Sign-in could not be completed. Please try again.')
    }
  }

  function clearSubmitFeedback() {
    setSubmitError(null)
    clearError()
  }

  return (
    <form
      noValidate
      onSubmit={handleSubmit(onValidSubmit)}
      className="grid gap-5"
      aria-describedby="login-form-note"
    >
      <Input
        {...register('email', { onChange: clearSubmitFeedback })}
        label="Email address"
        type="email"
        placeholder="you@example.com"
        autoComplete="email"
        autoCapitalize="none"
        spellCheck={false}
        inputMode="email"
        required
        error={errors.email?.message}
        className="min-h-12 text-base sm:text-sm"
      />

      <PasswordInput
        {...register('password', { onChange: clearSubmitFeedback })}
        label="Password"
        autoComplete="current-password"
        required
        error={errors.password?.message}
      />

      <div id="login-form-note" aria-live="polite" className="min-h-0">
        {(submitError ?? authError) && (
          <Alert variant="error" title="Could not sign in">
            {submitError ?? authError}
          </Alert>
        )}
        {errors.root?.message && <p role="alert" className="text-sm text-[#dc2626]">{errors.root.message}</p>}
      </div>

      <Button
        type="submit"
        size="large"
        loading={isSubmitting || operation === 'login'}
        disabled={isSubmitting || operation !== 'idle'}
        trailingIcon={operation === 'idle' && !isSubmitting && <ArrowRight aria-hidden="true" className="size-4" />}
        className="min-h-12 w-full rounded-lg bg-[#18181b] text-white hover:bg-[#27272a] focus-visible:outline-[#047857]"
      >
        {operation === 'login' ? 'Signing in…' : 'Sign in'}
      </Button>
      {isSubmitting && <SlowSignInNotice />}

      <p className="text-center text-sm text-[#52525b]">
        New to CareerLens AI?{' '}
        <Link to="/register" className="font-semibold text-[#047857] underline-offset-4 hover:underline focus-visible:rounded-sm">
          Create an account
        </Link>
      </p>
    </form>
  )
}
