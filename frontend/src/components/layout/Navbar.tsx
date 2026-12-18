import { useEffect, useState } from 'react'
import { Menu, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Container } from '../ui'
import { Alert } from '../ui/Alert'
import { useAuth } from '../../context/useAuth'
import { Logo } from './Logo'

const links = [
  { label: 'Features', href: '#features' },
  { label: 'How it works', href: '#how-it-works' },
  { label: 'View example', href: '#product-preview' },
]

export function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false)
  const navigate = useNavigate()
  const { user, status, operation, error, logout, refreshCurrentUser, clearError } = useAuth()

  useEffect(() => {
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setMenuOpen(false)
    }

    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [])

  function closeMenu() {
    setMenuOpen(false)
  }

  async function handleLogout() {
    clearError()
    try {
      await logout()
      navigate('/', { replace: true })
    } catch {
      // The context retains the user and safe error message so sign-out can be retried.
    }
  }

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background">
      <Container className="relative flex min-h-16 items-center justify-between gap-4">
        <a href="#top" aria-label="CareerLens AI home" onClick={closeMenu} className="rounded-sm focus-visible:outline-offset-4">
          <Logo />
        </a>

        <button
          type="button"
          className="inline-flex size-11 items-center justify-center rounded-control text-heading transition-colors hover:bg-subtle focus-visible:outline-offset-2 md:hidden"
          aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={menuOpen}
          aria-controls="primary-navigation"
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? <X aria-hidden="true" className="size-5" /> : <Menu aria-hidden="true" className="size-5" />}
        </button>

        <nav
          id="primary-navigation"
          aria-label="Main navigation"
          className={`${menuOpen ? 'flex' : 'hidden'} absolute left-0 right-0 top-full flex-col gap-1 border-b border-border bg-background px-4 pb-4 pt-2 md:static md:flex md:flex-row md:items-center md:gap-7 md:border-0 md:bg-transparent md:p-0`}
        >
          {links.map((link) => (
            <a
              key={link.href}
              href={link.href}
              onClick={closeMenu}
              className="rounded-control px-3 py-3 text-sm font-medium text-secondary transition-colors duration-ui hover:text-heading focus-visible:text-heading md:px-0 md:py-2"
            >
              {link.label}
            </a>
          ))}
          {status === 'authenticated' && user ? (
            <>
              <span className="max-w-40 truncate px-3 py-2 text-sm font-medium text-heading" title={user.full_name}>
                {user.full_name}
              </span>
              <Link
                to="/analyze"
                onClick={closeMenu}
                className="rounded-control px-3 py-3 text-sm font-medium text-secondary transition-colors duration-ui hover:text-heading focus-visible:text-heading md:px-0 md:py-2"
              >
                Workspace
              </Link>
              <Button
                size="medium"
                variant="outline"
                loading={operation === 'logout'}
                disabled={operation !== 'idle'}
                className="mt-1 w-full md:ml-1 md:mt-0 md:w-auto"
                onClick={() => { closeMenu(); void handleLogout() }}
              >
                {operation === 'logout' ? 'Signing out…' : 'Sign out'}
              </Button>
            </>
          ) : status === 'checking' ? (
            <span role="status" className="px-3 py-3 text-sm text-muted">Checking session…</span>
          ) : status === 'unavailable' ? (
            <div className="flex flex-col gap-2 md:flex-row md:items-center">
              <span role="status" className="px-3 py-2 text-xs text-secondary">
                Account status unavailable
              </span>
              <Button size="small" variant="ghost" onClick={() => { void refreshCurrentUser() }}>
                Retry
              </Button>
            </div>
          ) : (
            <>
              <Link
                to="/login"
                onClick={closeMenu}
                className="rounded-control px-3 py-3 text-sm font-medium text-secondary transition-colors duration-ui hover:text-heading focus-visible:text-heading md:px-0 md:py-2"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                onClick={closeMenu}
                className="mt-1 inline-flex min-h-10 w-full items-center justify-center rounded-control bg-primary px-3.5 text-sm font-medium text-white transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary md:ml-1 md:mt-0 md:w-auto"
              >
                Get started
              </Link>
            </>
          )}
        </nav>
        {error && status !== 'unauthenticated' && (
          <div className="absolute left-4 right-4 top-full mt-2 md:left-auto md:right-8 md:w-96">
            <Alert variant="error" title="Authentication notice" onDismiss={clearError}>
              {error}
            </Alert>
          </div>
        )}
      </Container>
    </header>
  )
}
