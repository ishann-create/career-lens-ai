import { ArrowLeft, ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Logo } from '../components/layout/Logo'
import { Container } from '../components/ui'

function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="border-b border-border bg-white py-4"><Container><Link to="/" aria-label="CareerLens AI home"><Logo /></Link></Container></header>
      <main id="main-content" tabIndex={-1} className="grid flex-1 place-items-center px-4 py-16 text-center">
        <div className="max-w-lg">
          <p className="font-mono text-sm text-accent">404</p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-heading">Page not found</h1>
          <p className="mt-3 text-sm leading-6 text-secondary">This page may have moved, or the address may be incorrect.</p>
          <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
            <Link to="/" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control bg-primary px-4 text-sm font-medium text-white hover:bg-primary-hover"><ArrowLeft aria-hidden="true" className="size-4" />Back to home</Link>
            <Link to="/analyze" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-control border border-border bg-white px-4 text-sm font-medium text-heading hover:bg-subtle">Start analysis<ArrowRight aria-hidden="true" className="size-4" /></Link>
          </div>
        </div>
      </main>
    </div>
  )
}

export default NotFoundPage
