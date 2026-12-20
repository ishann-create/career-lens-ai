import { Menu } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import type { RefObject } from 'react'
import { Container } from '../ui'
import { Logo } from './Logo'

interface WorkspaceHeaderProps {
  onMenuClick: () => void
  menuButtonRef: RefObject<HTMLButtonElement | null>
  drawerOpen: boolean
}

const pageNames: Record<string, string> = {
  '/analyze': 'New analysis',
  '/dashboard': 'Dashboard',
  '/history': 'Analysis history',
  '/results': 'Results',
  '/recommendations': 'Recommendations',
  '/interview': 'Interview prep',
}

export function WorkspaceHeader({ onMenuClick, menuButtonRef, drawerOpen }: WorkspaceHeaderProps) {
  const { pathname } = useLocation()
  const pageName = pageNames[pathname] ?? 'Workspace'

  return (
    <header className="sticky top-0 z-20 h-16 border-b border-border bg-background">
      <Container className="flex h-full max-w-none items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <button
            ref={menuButtonRef}
            type="button"
            onClick={onMenuClick}
            className="grid size-10 place-items-center rounded-control text-secondary transition-colors hover:bg-subtle hover:text-heading focus-visible:outline-offset-2 lg:hidden"
            aria-label={drawerOpen ? 'Workspace navigation open' : 'Open workspace navigation'}
            aria-haspopup="dialog"
            aria-expanded={drawerOpen}
            aria-controls={drawerOpen ? 'workspace-mobile-drawer' : undefined}
          >
            <Menu aria-hidden="true" className="size-5" />
          </button>
          <span className="lg:hidden"><Logo /></span>
          <p className="hidden text-sm font-medium text-heading lg:block">{pageName}</p>
        </div>
        <p className="hidden text-xs text-muted sm:block">Career workspace</p>
      </Container>
    </header>
  )
}
