import { ArrowLeft, FilePlus2, Lightbulb, MessageSquareText, ScanSearch, X } from 'lucide-react'
import { NavLink, Link } from 'react-router-dom'
import { Logo } from './Logo'

interface SidebarProps {
  mobile?: boolean
  onNavigate?: () => void
  onClose?: () => void
}

const workspaceLinks = [
  { to: '/analyze', label: 'New analysis', icon: FilePlus2 },
  { to: '/results', label: 'Results', icon: ScanSearch },
  { to: '/recommendations', label: 'Recommendations', icon: Lightbulb },
  { to: '/interview', label: 'Interview prep', icon: MessageSquareText },
]

export function Sidebar({ mobile = false, onNavigate, onClose }: SidebarProps) {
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

      <div className="border-t border-border p-3">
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
