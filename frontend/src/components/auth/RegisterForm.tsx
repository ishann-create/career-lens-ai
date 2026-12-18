import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { AuthenticationApiError } from '../../api/auth'
import { useAuth } from '../../context/useAuth'
import { registrationSchema } from '../../lib/authValidation'
import type { RegistrationFormValues } from '../../types/auth'
import { Button } from '../ui/Button'
import { Alert } from '../ui/Alert'
import { Input } from '../ui/Input'
import { PasswordInput } from './PasswordInput'
import { PasswordRequirements } from './PasswordRequirements'

export function RegisterForm() {
  const [submitError, setSubmitError] = useState<string | null>(null)
  const { register: createAccount, operation, error: authError, clearError } = useAuth()
  const navigate = useNavigate()
  const {
    control,
    register,
    handleSubmit,
    reset,
    trigger,
    formState: { errors, isSubmitting, touchedFields },
  } = useForm<RegistrationFormValues>({
    resolver: zodResolver(registrationSchema),
    mode: 'onBlur',
    reValidateMode: 'onChange',
    shouldFocusError: true,
    defaultValues: { fullName: '', email: '', password: '', confirmPassword: '' },
  })
  const password = useWatch({ control, name: 'password' }) ?? ''

  useEffect(() => {
    if (touchedFields.confirmPassword) {
      void trigger('confirmPassword')
    }
  }, [password, touchedFields.confirmPassword, trigger])

  async function onValidSubmit(values: RegistrationFormValues) {
    setSubmitError(null)
    clearError()
    try {
      await createAccount({
        full_name: values.fullName,
        email: values.email,
        password: values.password,
      })
      reset()
      navigate('/login', { replace: true, state: { registrationComplete: true } })
    } catch (error: unknown) {
      setSubmitError(error instanceof AuthenticationApiError
        ? error.message
        : 'Account creation could not be completed. Please try again.')
    }
  }

  function clearValidNotice() {
    setSubmitError(null)
    clearError()
  }

  return (
    <form
      noValidate
      onSubmit={handleSubmit(onValidSubmit)}
      className="grid gap-4"
      aria-describedby="register-form-note"
    >
      <Input
        {...register('fullName', { onChange: clearValidNotice })}
        label="Full name"
        type="text"
        placeholder="Your name"
        autoComplete="name"
        autoCapitalize="words"
        required
        error={errors.fullName?.message}
        className="min-h-12 text-base sm:text-sm"
      />

      <Input
        {...register('email', { onChange: clearValidNotice })}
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

      <div>
        <PasswordInput
          {...register('password', { onChange: clearValidNotice })}
          label="Password"
          autoComplete="new-password"
          required
          additionalDescriptionIds="password-requirements"
          error={errors.password?.message}
          helperText="Use a password phrase you can remember."
        />
        <PasswordRequirements value={password} />
      </div>

      <PasswordInput
        {...register('confirmPassword', { onChange: clearValidNotice })}
        label="Confirm password"
        autoComplete="new-password"
        required
        error={errors.confirmPassword?.message}
      />

      <div id="register-form-note" aria-live="polite" className="min-h-0">
        {(submitError ?? authError) && (
          <Alert variant="error" title="Could not create account">
            {submitError ?? authError}
          </Alert>
        )}
        {errors.root?.message && (
          <p role="alert" className="text-sm text-[#dc2626]">{errors.root.message}</p>
        )}
      </div>

      <Button
        type="submit"
        size="large"
        loading={isSubmitting || operation === 'register'}
        disabled={isSubmitting || operation !== 'idle'}
        trailingIcon={operation === 'idle' && !isSubmitting && <ArrowRight aria-hidden="true" className="size-4" />}
        className="min-h-12 w-full rounded-lg bg-[#18181b] text-white hover:bg-[#27272a] focus-visible:outline-[#047857]"
      >
        {operation === 'register' ? 'Creating account…' : 'Create account'}
      </Button>

      <p className="text-center text-sm text-[#52525b]">
        Already have an account?{' '}
        <Link to="/login" className="font-semibold text-[#047857] underline-offset-4 hover:underline focus-visible:rounded-sm">
          Sign in
        </Link>
      </p>
    </form>
  )
}
