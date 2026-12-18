import { useEffect, useRef } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import AnalyzePage from '../pages/AnalyzePage'
import DesignSystemPage from '../pages/DesignSystemPage'
import InterviewPage from '../pages/InterviewPage'
import LandingPage from '../pages/LandingPage'
import LoginPage from '../pages/LoginPage'
import NotFoundPage from '../pages/NotFoundPage'
import RecommendationsPage from '../pages/RecommendationsPage'
import RegisterPage from '../pages/RegisterPage'
import ResultsPage from '../pages/ResultsPage'
import { WorkspaceLayout } from '../components/layout/WorkspaceLayout'
import { AuthProvider } from '../context/AuthContext'
import { AnalysisProvider } from '../context/AnalysisContext'

const pageTitles: Record<string, string> = {
  '/login': 'Sign in | CareerLens AI',
  '/register': 'Create account | CareerLens AI',
  '/': 'CareerLens AI — Resume Analysis & Job Matching',
  '/analyze': 'Resume analysis | CareerLens AI',
  '/results': 'Analysis results | CareerLens AI',
  '/recommendations': 'Career recommendations | CareerLens AI',
  '/interview': 'Interview preparation | CareerLens AI',
  '/design-system': 'Design system | CareerLens AI',
}

function RouteEffects() {
  const { pathname } = useLocation()
  const previousPath = useRef(pathname)

  useEffect(() => {
    document.title = pageTitles[pathname] ?? 'Page not found | CareerLens AI'
    if (previousPath.current !== pathname) window.scrollTo(0, 0)
    previousPath.current = pathname
  }, [pathname])

  return null
}

function SkipToContent() {
  return (
    <a
      href="#main-content"
      className="sr-only fixed left-4 top-4 z-[100] rounded-control bg-primary px-4 py-3 text-sm font-medium text-white focus:not-sr-only focus:outline-none"
    >
      Skip to content
    </a>
  )
}

export function AppRoutes() {
  return (
    <BrowserRouter>
      <AnalysisProvider>
        <AuthProvider>
          <SkipToContent />
          <RouteEffects />
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route element={<WorkspaceLayout />}>
              <Route path="analyze" element={<AnalyzePage />} />
              <Route path="results" element={<ResultsPage />} />
              <Route path="recommendations" element={<RecommendationsPage />} />
              <Route path="interview" element={<InterviewPage />} />
            </Route>
            {import.meta.env.DEV && <Route path="/design-system" element={<DesignSystemPage />} />}
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </AuthProvider>
      </AnalysisProvider>
    </BrowserRouter>
  )
}
