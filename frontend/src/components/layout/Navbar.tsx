import { useEffect, useState } from 'react'
import { Menu, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Container } from '../ui'
import { Logo } from './Logo'

const links = [
  { label: 'Features', href: '#features' },
  { label: 'How it works', href: '#how-it-works' },
  { label: 'View example', href: '#product-preview' },
]

export function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false)
  const navigate = useNavigate()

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
          <Link
            to="/login"
            onClick={closeMenu}
            className="rounded-control px-3 py-3 text-sm font-medium text-secondary transition-colors duration-ui hover:text-heading focus-visible:text-heading md:px-0 md:py-2"
          >
            Sign in
          </Link>
          <Button size="medium" className="mt-1 w-full md:ml-1 md:mt-0 md:w-auto" onClick={() => { closeMenu(); navigate('/register') }}>
            Get started
          </Button>
        </nav>
      </Container>
    </header>
  )
}
