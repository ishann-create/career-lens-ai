import { AuthLayout } from '../components/auth/AuthLayout'
import { LoginForm } from '../components/auth/LoginForm'

export default function LoginPage() {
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
        <LoginForm />
      </section>
    </AuthLayout>
  )
}
