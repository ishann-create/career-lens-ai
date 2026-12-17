import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '../layout/Logo'

interface AuthLayoutProps {
  children: ReactNode
}

export function AuthLayout({ children }: AuthLayoutProps) {
  return (
    <div className="flex min-h-dvh flex-col bg-[#fafafa] text-[#18181b]">
      <header className="mx-auto flex min-h-16 w-full max-w-7xl items-center justify-between px-5 py-4 sm:px-8">
        <Link
          to="/"
          aria-label="CareerLens AI home"
          className="rounded-control focus-visible:outline-offset-4"
        >
          <Logo />
        </Link>
        <Link
          to="/"
          className="inline-flex min-h-11 items-center gap-2 rounded-control px-2 text-sm font-medium text-[#52525b] transition-colors hover:text-[#18181b] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#047857] sm:px-3"
        >
          <ArrowLeft aria-hidden="true" className="size-4" />
          <span>Back to home</span>
        </Link>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8 sm:py-14"
      >
        <div className="w-full max-w-[420px]">{children}</div>
      </main>
    </div>
  )
}
