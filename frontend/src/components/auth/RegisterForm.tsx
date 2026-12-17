import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { registrationSchema } from '../../lib/authValidation'
import type { RegistrationFormValues } from '../../types/auth'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { PasswordInput } from './PasswordInput'
import { PasswordRequirements } from './PasswordRequirements'

export function RegisterForm() {
  const [validNotice, setValidNotice] = useState(false)
  const {
    control,
    register,
    handleSubmit,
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

  function onValidSubmit() {
    setValidNotice(true)
  }

  function clearValidNotice() {
    setValidNotice(false)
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
        {validNotice && (
          <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm leading-5 text-emerald-900">
            Your details are valid. Account creation is not connected yet.
          </p>
        )}
        {errors.root?.message && (
          <p role="alert" className="text-sm text-[#dc2626]">{errors.root.message}</p>
        )}
      </div>

      <Button
        type="submit"
        size="large"
        loading={isSubmitting}
        disabled={isSubmitting}
        trailingIcon={!isSubmitting && <ArrowRight aria-hidden="true" className="size-4" />}
        className="min-h-12 w-full rounded-lg bg-[#18181b] text-white hover:bg-[#27272a] focus-visible:outline-[#047857]"
      >
        Create account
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
