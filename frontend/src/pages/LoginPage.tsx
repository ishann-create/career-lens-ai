import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AuthLayout } from '../components/auth/AuthLayout'
import { LoginForm } from '../components/auth/LoginForm'
import { Alert } from '../components/ui/Alert'

function hasRegistrationNotice(value: unknown): boolean {
  return typeof value === 'object'
    && value !== null
    && 'registrationComplete' in value
    && value.registrationComplete === true
}

export default function LoginPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const [registrationComplete] = useState(() => hasRegistrationNotice(location.state))

  useEffect(() => {
    if (registrationComplete) {
      navigate('/login', { replace: true, state: null })
    }
  }, [navigate, registrationComplete])

  return (
    <AuthLayout>
      <section aria-labelledby="login-heading">
        <div className="mb-8">
          <h1 id="login-heading" className="text-[1.85rem] font-semibold tracking-[-0.04em] text-[#18181b] sm:text-[2rem]">
            Welcome back
          </h1>
          <p className="mt-2 text-sm leading-6 text-[#52525b]">
            Sign in to continue to your workspace.
          </p>
        </div>
        {registrationComplete && (
          <Alert variant="success" title="Account created" className="mb-5">
            Your account is ready. Sign in to continue.
          </Alert>
        )}
        <LoginForm />
      </section>
    </AuthLayout>
  )
}
