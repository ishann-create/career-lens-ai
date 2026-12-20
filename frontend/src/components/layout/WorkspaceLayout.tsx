import { useEffect, useRef, useState } from 'react'
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../context/useAuth'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Spinner } from '../ui/Spinner'
import { Sidebar } from './Sidebar'
import { WorkspaceHeader } from './WorkspaceHeader'

export function WorkspaceLayout() {
  const [drawerOpen, setDrawerOpen] = useState(false)
  const { user, status, operation, error, logout, refreshCurrentUser, clearError } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const menuButtonRef = useRef<HTMLButtonElement>(null)
  const drawerRef = useRef<HTMLElement>(null)

  async function handleLogout() {
    clearError()
    try {
      await logout()
      navigate('/', { replace: true })
    } catch {
      // AuthContext keeps the user signed in and exposes safe retry feedback.
    }
  }

  useEffect(() => {
    if (!drawerOpen) return

    const menuButton = menuButtonRef.current
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    drawerRef.current?.querySelector<HTMLElement>('a[href], button:not([disabled])')?.focus()

    function handleKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setDrawerOpen(false)
        return
      }

      if (event.key !== 'Tab' || !drawerRef.current) return
      const focusable = Array.from(drawerRef.current.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ))
      if (focusable.length === 0) return

      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (!drawerRef.current.contains(document.activeElement)) {
        event.preventDefault()
        first.focus()
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', handleKeyDown)
      menuButton?.focus()
    }
  }, [drawerOpen])

  if (status === 'checking') {
    return (
      <main className="grid min-h-screen place-items-center bg-background p-6">
        <div aria-live="polite" className="flex items-center gap-3 text-sm text-secondary">
          <Spinner size="small" />
          Checking your session…
        </div>
      </main>
    )
  }

  if (status === 'unauthenticated') {
    return <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />
  }

  if (status === 'unavailable' || !user) {
    return (
      <main className="mx-auto grid min-h-screen w-full max-w-lg content-center gap-4 bg-background p-6">
        <Alert variant="warning" title="Account status unavailable">
          CareerLens AI could not verify your session. Try again when the authentication service is available.
        </Alert>
        <Button variant="outline" onClick={() => { void refreshCurrentUser() }}>
          Retry session check
        </Button>
        <Button variant="ghost" onClick={() => navigate('/login', { replace: true })}>
          Go to sign in
        </Button>
      </main>
    )
  }

  return (
    <div className="flex min-h-screen bg-background">
      <Sidebar
        user={user}
        authStatus={status}
        logoutPending={operation === 'logout'}
        logoutError={error}
        onLogout={handleLogout}
        onClearLogoutError={clearError}
        onRetryAuth={() => { void refreshCurrentUser() }}
      />
      <div className="flex min-h-screen min-w-0 flex-1 flex-col">
        <WorkspaceHeader onMenuClick={() => setDrawerOpen(true)} menuButtonRef={menuButtonRef} drawerOpen={drawerOpen} />
        <main id="main-content" tabIndex={-1} className="w-full flex-1 px-4 py-8 sm:px-6 sm:py-10 lg:px-8">
          <div className="mx-auto w-full max-w-[1040px]"><Outlet /></div>
        </main>
      </div>

      {drawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation drawer"
            tabIndex={-1}
            onClick={() => setDrawerOpen(false)}
            className="absolute inset-0 bg-zinc-950/25"
          />
          <aside
            ref={drawerRef}
            id="workspace-mobile-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Workspace navigation"
            className="relative z-10 h-full w-fit max-w-full shadow-popover"
          >
            <Sidebar
              mobile
              user={user}
              authStatus={status}
              logoutPending={operation === 'logout'}
              logoutError={error}
              onLogout={handleLogout}
              onClearLogoutError={clearError}
              onRetryAuth={() => { void refreshCurrentUser() }}
              onNavigate={() => setDrawerOpen(false)}
              onClose={() => setDrawerOpen(false)}
            />
          </aside>
        </div>
      )}
    </div>
  )
}
