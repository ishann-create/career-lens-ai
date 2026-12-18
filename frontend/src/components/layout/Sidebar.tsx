import { ArrowLeft, FilePlus2, Lightbulb, LogOut, MessageSquareText, ScanSearch, X } from 'lucide-react'
import { NavLink, Link } from 'react-router-dom'
import type { AuthenticatedUser, AuthenticationStatus } from '../../types/auth'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Logo } from './Logo'

interface SidebarProps {
  mobile?: boolean
  onNavigate?: () => void
  onClose?: () => void
  user: AuthenticatedUser | null
  authStatus: AuthenticationStatus
  logoutPending: boolean
  logoutError: string | null
  onLogout: () => void | Promise<void>
  onClearLogoutError: () => void
  onRetryAuth: () => void
}

const workspaceLinks = [
  { to: '/analyze', label: 'New analysis', icon: FilePlus2 },
  { to: '/results', label: 'Results', icon: ScanSearch },
  { to: '/recommendations', label: 'Recommendations', icon: Lightbulb },
  { to: '/interview', label: 'Interview prep', icon: MessageSquareText },
]

export function Sidebar({
  mobile = false,
  onNavigate,
  onClose,
  user,
  authStatus,
  logoutPending,
  logoutError,
  onLogout,
  onClearLogoutError,
  onRetryAuth,
}: SidebarProps) {
  const initials = user?.full_name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('')

  return (
    <aside
      className={mobile
        ? 'flex h-full w-[min(18rem,calc(100vw-3rem))] flex-col border-r border-border bg-white'
        : 'sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-border bg-white lg:flex'}
    >
      <div className="flex h-16 items-center justify-between border-b border-border px-5">
        <Link to="/" aria-label="CareerLens AI home" onClick={onNavigate} className="rounded-sm">
          <Logo />
        </Link>
        {mobile && (
          <button type="button" onClick={onClose} aria-label="Close navigation drawer" className="grid size-10 place-items-center rounded-control text-secondary hover:bg-subtle hover:text-heading">
            <X aria-hidden="true" className="size-5" />
          </button>
        )}
      </div>

      <nav aria-label="Workspace navigation" className="flex-1 space-y-1 px-3 py-5">
        {workspaceLinks.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end
            onClick={onNavigate}
            className={({ isActive }) => `flex min-h-10 items-center gap-3 rounded-control px-3 text-sm transition-colors duration-ui ${isActive ? 'bg-subtle font-medium text-heading' : 'text-secondary hover:bg-subtle hover:text-heading'}`}
          >
            <Icon aria-hidden="true" className="size-[17px] shrink-0" strokeWidth={1.8} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="grid gap-3 border-t border-border p-3">
        {logoutError && (
          <Alert
            variant="error"
            title="Authentication notice"
            onDismiss={onClearLogoutError}
            className="text-xs"
          >
            {logoutError}
          </Alert>
        )}
        {user ? (
          <div className="flex min-w-0 items-center gap-2.5 px-2 py-1">
            <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-full bg-emerald-50 text-xs font-semibold text-emerald-900">
              {initials}
            </span>
            <span className="min-w-0 truncate text-sm font-medium text-heading" title={user.full_name}>
              {user.full_name}
            </span>
          </div>
        ) : authStatus === 'checking' ? (
          <p role="status" className="px-3 py-2 text-xs text-muted">Checking account…</p>
        ) : authStatus === 'unavailable' ? (
          <div className="grid gap-1 px-2">
            <p role="status" className="text-xs text-secondary">Account status unavailable</p>
            <Button variant="ghost" size="small" onClick={onRetryAuth}>Retry check</Button>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2 px-1">
            <Link to="/login" onClick={onNavigate} className="rounded-control px-2 py-2 text-center text-xs font-medium text-secondary hover:bg-subtle hover:text-heading">
              Sign in
            </Link>
            <Link to="/register" onClick={onNavigate} className="rounded-control bg-primary px-2 py-2 text-center text-xs font-medium text-white hover:bg-primary-hover">
              Create account
            </Link>
          </div>
        )}
        {user && (
          <Button
            variant="outline"
            size="medium"
            className="w-full"
            disabled={logoutPending}
            loading={logoutPending}
            icon={!logoutPending && <LogOut aria-hidden="true" className="size-4" />}
            onClick={() => { void onLogout() }}
          >
            {logoutPending ? 'Signing out…' : 'Sign out'}
          </Button>
        )}
        <NavLink
          to="/"
          end
          onClick={onNavigate}
          className={({ isActive }) => `flex min-h-10 items-center gap-3 rounded-control px-3 text-sm transition-colors duration-ui ${isActive ? 'bg-subtle font-medium text-heading' : 'text-secondary hover:bg-subtle hover:text-heading'}`}
        >
          <ArrowLeft aria-hidden="true" className="size-[17px] shrink-0" strokeWidth={1.8} />
          <span>Back to home</span>
        </NavLink>
      </div>
    </aside>
  )
}
