import { lazy, Suspense, useEffect, useRef } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import { WorkspaceLayout } from '../components/layout/WorkspaceLayout'
import { AuthProvider } from '../context/AuthContext'
import { AnalysisProvider } from '../context/AnalysisContext'

const AnalyzePage = lazy(() => import('../pages/AnalyzePage'))
const DesignSystemPage = lazy(() => import('../pages/DesignSystemPage'))
const InterviewPage = lazy(() => import('../pages/InterviewPage'))
const LandingPage = lazy(() => import('../pages/LandingPage'))
const LoginPage = lazy(() => import('../pages/LoginPage'))
const NotFoundPage = lazy(() => import('../pages/NotFoundPage'))
const RecommendationsPage = lazy(() => import('../pages/RecommendationsPage'))
const RegisterPage = lazy(() => import('../pages/RegisterPage'))
const ResultsPage = lazy(() => import('../pages/ResultsPage'))
const DashboardPage = lazy(() => import('../pages/DashboardPage'))
const AnalysisHistoryPage = lazy(() => import('../pages/AnalysisHistoryPage'))
const SavedAnalysisPage = lazy(() => import('../pages/SavedAnalysisPage'))
const PersistentInterviewPage = lazy(() => import('../pages/PersistentInterviewPage'))

const pageTitles: Record<string, string> = {
  '/login': 'Sign in | CareerLens AI',
  '/register': 'Create account | CareerLens AI',
  '/': 'CareerLens AI — Resume Analysis & Job Matching',
  '/analyze': 'Resume analysis | CareerLens AI',
  '/dashboard': 'Dashboard | CareerLens AI',
  '/history': 'Analysis history | CareerLens AI',
  '/results': 'Analysis results | CareerLens AI',
  '/recommendations': 'Career recommendations | CareerLens AI',
  '/interview': 'Interview preparation | CareerLens AI',
  '/design-system': 'Design system | CareerLens AI',
}

function RouteEffects() {
  const { pathname } = useLocation()
  const previousPath = useRef(pathname)

  useEffect(() => {
    document.title = pathname.startsWith('/history/')
      ? 'Saved analysis | CareerLens AI'
      : pathname.startsWith('/interview-sessions/')
        ? 'Interview practice | CareerLens AI'
      : pageTitles[pathname] ?? 'Page not found | CareerLens AI'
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

function RouteLoading() {
  return (
    <div className="grid min-h-64 place-items-center">
      <p role="status" aria-live="polite" className="text-sm text-secondary">
        Loading page…
      </p>
    </div>
  )
}

export function AppRoutes() {
  return (
    <BrowserRouter>
      <AnalysisProvider>
        <AuthProvider>
          <SkipToContent />
          <RouteEffects />
          <Suspense fallback={<RouteLoading />}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route element={<WorkspaceLayout />}>
                <Route path="dashboard" element={<DashboardPage />} />
                <Route path="analyze" element={<AnalyzePage />} />
                <Route path="history" element={<AnalysisHistoryPage />} />
                <Route path="history/:analysisId" element={<SavedAnalysisPage />} />
                <Route path="interview-sessions/:sessionId" element={<PersistentInterviewPage />} />
                <Route path="results" element={<ResultsPage />} />
                <Route path="recommendations" element={<RecommendationsPage />} />
                <Route path="interview" element={<InterviewPage />} />
              </Route>
              {import.meta.env.DEV && <Route path="/design-system" element={<DesignSystemPage />} />}
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </Suspense>
        </AuthProvider>
      </AnalysisProvider>
    </BrowserRouter>
  )
}
