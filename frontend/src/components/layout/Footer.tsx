import { Container } from '../ui'
import { Logo } from './Logo'

export function Footer() {
  const year = new Date().getFullYear()

  return (
    <footer className="border-t border-border bg-background py-6">
      <Container className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-2">
          <a href="#top" className="w-fit rounded-sm" aria-label="CareerLens AI, back to top"><Logo /></a>
          <p className="text-xs text-muted">© {year} CareerLens AI</p>
        </div>
        <nav aria-label="Footer navigation" className="flex flex-wrap gap-x-6 gap-y-2 text-xs font-medium text-secondary">
          <a className="rounded-sm hover:text-heading" href="#features">Features</a>
          <a className="rounded-sm hover:text-heading" href="#how-it-works">How it works</a>
          <a className="rounded-sm hover:text-heading" href="#top">Back to top</a>
        </nav>
      </Container>
    </footer>
  )
}
