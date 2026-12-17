import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link } from 'react-router-dom'
import { loginSchema } from '../../lib/authValidation'
import type { LoginFormValues } from '../../types/auth'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { PasswordInput } from './PasswordInput'

export function LoginForm() {
  const [validNotice, setValidNotice] = useState(false)
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    mode: 'onBlur',
    reValidateMode: 'onChange',
    shouldFocusError: true,
    defaultValues: { email: '', password: '' },
  })

  function onValidSubmit() {
    setValidNotice(true)
  }

  return (
    <form
      noValidate
      onSubmit={handleSubmit(onValidSubmit)}
      className="grid gap-5"
      aria-describedby="login-form-note"
    >
      <Input
        {...register('email', { onChange: () => setValidNotice(false) })}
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
        {...register('password', { onChange: () => setValidNotice(false) })}
        label="Password"
        autoComplete="current-password"
        required
        error={errors.password?.message}
      />

      <div id="login-form-note" aria-live="polite" className="min-h-0">
        {validNotice && (
          <p role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-sm leading-5 text-emerald-900">
            Your details are valid. Authentication connection is pending.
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
        Sign in
      </Button>

      <p className="text-center text-sm text-[#52525b]">
        New to CareerLens AI?{' '}
        <Link to="/register" className="font-semibold text-[#047857] underline-offset-4 hover:underline focus-visible:rounded-sm">
          Create an account
        </Link>
      </p>
    </form>
  )
}
