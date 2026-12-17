import { AuthLayout } from '../components/auth/AuthLayout'
import { RegisterForm } from '../components/auth/RegisterForm'

export default function RegisterPage() {
  return (
    <AuthLayout>
      <section aria-labelledby="register-heading">
        <div className="mb-7">
          <h1 id="register-heading" className="text-[1.85rem] font-semibold tracking-[-0.04em] text-[#18181b] sm:text-[2rem]">
            Create your account
          </h1>
          <p className="mt-2 text-sm leading-6 text-[#52525b]">
            Start building your career workspace.
          </p>
        </div>
        <RegisterForm />
      </section>
    </AuthLayout>
  )
}
