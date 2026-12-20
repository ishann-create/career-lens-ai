import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowRight, FilePlus2, History, ScanSearch } from 'lucide-react'
import { Link } from 'react-router-dom'
import { AnalysisHistoryApiError, fetchAnalysisHistory } from '../api/analyses'
import { useAuth } from '../context/useAuth'
import type { AnalysisHistoryPage } from '../types/savedAnalysis'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader } from '../components/ui/Card'
import { Spinner } from '../components/ui/Spinner'
import { fetchRecentPreparation, type RecentPreparation } from '../api/savedGuidance'

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function formatScore(value: number | null): string {
  return value === null ? 'Unavailable' : `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}%`
}

export default function DashboardPage() {
  const { user } = useAuth()
  const [loadState, setLoadState] = useState<{ key: string; data: AnalysisHistoryPage | null; preparation: RecentPreparation | null; error: string | null; preparationError: string | null } | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const requestKey = `${user?.id ?? ''}:${reloadKey}`

  const retry = useCallback(() => setReloadKey((value) => value + 1), [])

  useEffect(() => {
    const controller = new AbortController()
    void Promise.allSettled([
      fetchAnalysisHistory(1, 5, controller.signal),
      fetchRecentPreparation(controller.signal),
    ]).then(([historyResult, preparationResult]) => {
      if (controller.signal.aborted) return
      setLoadState({
        key: requestKey,
        data: historyResult.status === 'fulfilled' ? historyResult.value : null,
        preparation: preparationResult.status === 'fulfilled' ? preparationResult.value : null,
        error: historyResult.status === 'rejected'
          ? historyResult.reason instanceof AnalysisHistoryApiError ? historyResult.reason.message : 'Saved analyses could not be loaded.'
          : null,
        preparationError: preparationResult.status === 'rejected'
          ? 'Saved recommendations and interview sessions could not be loaded.'
          : null,
      })
    })
    return () => controller.abort()
  }, [requestKey])

  const loading = loadState?.key !== requestKey
  const data = loading ? null : loadState.data
  const preparation = loading ? null : loadState.preparation
  const preparationError = loading ? null : loadState.preparationError
  const error = loading ? null : loadState.error
  const firstName = user?.full_name.trim().split(/\s+/)[0] || 'there'
  const latest = data?.items[0]

  return (
    <section className="grid gap-8" aria-labelledby="dashboard-heading">
      <header className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-accent">Your workspace</p>
          <h1 id="dashboard-heading" className="mt-2 break-words text-2xl font-semibold tracking-tight text-heading sm:text-3xl">Welcome back, {firstName}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Review saved reports or start a new resume comparison.</p>
        </div>
        <Link to="/analyze" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-control bg-primary px-4 text-sm font-semibold text-white transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          <FilePlus2 aria-hidden="true" className="size-4" />New analysis
        </Link>
      </header>

      {error && <Alert variant="error" title="Saved analyses are unavailable"><span>{error}</span><span className="mt-2 block"><Button variant="outline" size="small" onClick={retry}>Try again</Button></span></Alert>}

      <div className="grid gap-4 sm:grid-cols-3">
        <MetricCard label="Saved analyses" value={loading ? null : data?.total_items ?? 0} loading={loading} icon={<History aria-hidden="true" className="size-4" />} />
        <MetricCard label="Latest match score" value={loading ? null : latest ? formatScore(latest.overall_match_score) : '—'} loading={loading} icon={<ScanSearch aria-hidden="true" className="size-4" />} />
        <MetricCard label="Required skill coverage" value={loading ? null : latest ? formatScore(latest.required_skill_coverage) : '—'} loading={loading} icon={<ArrowRight aria-hidden="true" className="size-4" />} />
      </div>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <div><h2 className="text-base font-semibold text-heading">Recent analyses</h2><p className="mt-1 text-sm text-secondary">Your latest saved reports, newest first.</p></div>
          <Link to="/history" className="inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-secondary hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">View all history<ArrowRight aria-hidden="true" className="size-4" /></Link>
        </CardHeader>
        <CardContent>
          {loading ? <div className="flex min-h-28 items-center justify-center gap-3 text-sm text-secondary" role="status"><Spinner size="small" />Loading your recent reports…</div>
            : error ? <p className="py-5 text-sm text-secondary">Retry to load your saved reports.</p>
              : !data?.items.length ? <div className="grid justify-items-center gap-3 rounded-control border border-dashed border-border px-5 py-10 text-center"><span className="grid size-11 place-items-center rounded-full bg-subtle text-secondary"><History aria-hidden="true" className="size-5" /></span><h3 className="text-sm font-semibold text-heading">No saved analyses yet</h3><p className="max-w-sm text-sm leading-6 text-secondary">Your analyses are only saved when you choose that option on the analysis form.</p><Link to="/analyze" className="mt-1 inline-flex min-h-10 items-center gap-2 rounded-control bg-primary px-3.5 text-sm font-medium text-white hover:bg-primary-hover"><FilePlus2 aria-hidden="true" className="size-4" />Start an analysis</Link></div>
                : <ul className="divide-y divide-border">{data.items.map((item) => <li key={item.id} className="flex min-w-0 flex-col gap-3 py-4 first:pt-1 sm:flex-row sm:items-center sm:justify-between"><div className="min-w-0"><p className="break-words text-sm font-medium text-heading">{item.job_title?.trim() || 'Untitled role'}</p><p className="mt-1 text-xs text-secondary">Saved {formatDate(item.created_at)}</p></div><div className="flex items-center justify-between gap-4 sm:justify-end"><span className="text-sm tabular-nums text-secondary">{formatScore(item.overall_match_score)}</span><Link to={`/history/${encodeURIComponent(item.id)}`} className="inline-flex min-h-10 items-center gap-1.5 rounded-control border border-border px-3 text-sm font-medium text-heading hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">Open<ArrowRight aria-hidden="true" className="size-4" /></Link></div></li>)}</ul>}
        </CardContent>
      </Card>
      {preparationError && <Alert variant="warning" title="Saved preparation is unavailable">{preparationError}</Alert>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><h2 className="text-base font-semibold text-heading">Continue interview practice</h2><p className="mt-1 text-sm text-secondary">Your unfinished sessions are saved and can be resumed.</p></CardHeader><CardContent>{loading ? <div role="status" className="flex items-center gap-2 text-sm text-secondary"><Spinner size="small"/>Loading sessions…</div> : preparation?.incomplete_interviews.length ? <ul className="grid gap-3">{preparation.incomplete_interviews.map((session) => <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3 first:border-0 first:pt-0"><div><p className="text-sm font-medium text-heading">{session.difficulty} · {session.generated_question_count} questions</p><p className="mt-1 text-xs text-secondary">{session.questions.filter((question) => question.answer.is_practiced).length} practiced · {session.source === 'groq' ? 'Groq AI' : session.source === 'ollama' ? 'Ollama AI' : 'rule-based fallback'}</p></div><Link to={`/interview-sessions/${session.id}`} className="rounded-control border border-border px-3 py-2 text-sm font-medium text-heading hover:bg-subtle">Continue practicing</Link></li>)}</ul> : <p className="text-sm text-secondary">No unfinished sessions. Open a saved report to start practice.</p>}</CardContent></Card>
        <Card><CardHeader><h2 className="text-base font-semibold text-heading">Recent recommendations</h2><p className="mt-1 text-sm text-secondary">Saved guidance generated from your analysis history.</p></CardHeader><CardContent>{loading ? <div role="status" className="flex items-center gap-2 text-sm text-secondary"><Spinner size="small"/>Loading recommendations…</div> : preparation?.recent_recommendations.length ? <ul className="grid gap-3">{preparation.recent_recommendations.slice(0, 3).map((item) => <li key={item.id} className="border-t border-border pt-3 first:border-0 first:pt-0"><p className="text-xs text-secondary">{item.source === 'groq' ? 'Groq' : item.source === 'ollama' ? 'Ollama' : 'Rule-based fallback'} · {formatDate(item.created_at)}</p><p className="mt-1 line-clamp-2 text-sm text-heading">{item.recommendations.career_assessment}</p><Link to={`/history/${item.analysis_id}`} className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-accent">Open report<ArrowRight aria-hidden="true" className="size-4"/></Link></li>)}</ul> : <p className="text-sm text-secondary">No saved recommendations yet. Generate them from a saved analysis.</p>}</CardContent></Card>
        <Card><CardHeader><h2 className="text-base font-semibold text-heading">Recent interview activity</h2><p className="mt-1 text-sm text-secondary">Saved question sets and practice summaries.</p></CardHeader><CardContent>{loading ? <div role="status" className="flex items-center gap-2 text-sm text-secondary"><Spinner size="small"/>Loading interview activity…</div> : preparation?.recent_interviews.length ? <ul className="grid gap-3">{preparation.recent_interviews.map((session) => <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3 first:border-0 first:pt-0"><div><p className="text-sm font-medium text-heading">{session.difficulty} · {session.generated_question_count} questions</p><p className="mt-1 text-xs text-secondary">{session.status.replaceAll('_', ' ')} · {formatDate(session.created_at)}</p></div><Link to={`/interview-sessions/${session.id}`} className="text-sm font-medium text-accent">{session.status === 'completed' ? 'Review' : 'Open'}</Link></li>)}</ul> : <p className="text-sm text-secondary">No interview activity yet.</p>}</CardContent></Card>
      </div>
    </section>
  )
}

function MetricCard({ label, value, loading, icon }: { label: string; value: number | string | null; loading: boolean; icon: ReactNode }) {
  return <Card className="min-w-0"><CardContent className="flex min-h-28 items-center gap-4"><span className="grid size-10 shrink-0 place-items-center rounded-control bg-accent-background text-accent">{icon}</span><div className="min-w-0"><p className="text-xs font-medium text-secondary">{label}</p>{loading ? <span className="mt-2 block h-7 w-24 animate-pulse rounded bg-subtle" aria-hidden="true" /> : <p className="mt-1 break-words text-xl font-semibold tabular-nums text-heading">{value}</p>}</div></CardContent></Card>
}
