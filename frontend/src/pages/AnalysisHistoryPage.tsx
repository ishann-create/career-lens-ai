import { useEffect, useState } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import { ArrowLeft, ArrowRight, FilePlus2, History, Trash2 } from 'lucide-react'
import { AnalysisHistoryApiError, deleteSavedAnalysis, fetchAnalysisHistory } from '../api/analyses'
import { DeleteAnalysisDialog } from '../components/analysis/DeleteAnalysisDialog'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card, CardContent } from '../components/ui/Card'
import { Spinner } from '../components/ui/Spinner'
import { useAnalysis } from '../context/useAnalysis'
import { useAuth } from '../context/useAuth'
import type { AnalysisHistoryItem, AnalysisHistoryPage } from '../types/savedAnalysis'

const PAGE_SIZE = 10

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function metric(value: number | null): string {
  return value === null ? 'Unavailable' : `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}%`
}

export default function AnalysisHistoryPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const pageParam = Number(searchParams.get('page') ?? '1')
  const page = Number.isSafeInteger(pageParam) && pageParam >= 1 ? pageParam : 1
  const { user } = useAuth()
  const { result, clearAnalysis } = useAnalysis()
  const [loadState, setLoadState] = useState<{ key: string; data: AnalysisHistoryPage | null; error: string | null } | null>(null)
  const [reloadVersion, setReloadVersion] = useState(0)
  const [selected, setSelected] = useState<AnalysisHistoryItem | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const [deletePending, setDeletePending] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const requestKey = `${user?.id ?? ''}:${page}:${reloadVersion}`

  useEffect(() => {
    const rawPage = searchParams.get('page')
    if (rawPage === null || (Number.isSafeInteger(Number(rawPage)) && Number(rawPage) >= 1)) return
    const normalized = new URLSearchParams(searchParams)
    normalized.delete('page')
    setSearchParams(normalized, { replace: true })
  }, [searchParams, setSearchParams])

  useEffect(() => {
    const controller = new AbortController()
    void fetchAnalysisHistory(page, PAGE_SIZE, controller.signal)
      .then((resultPage) => setLoadState({ key: requestKey, data: resultPage, error: null }))
      .catch((requestError: unknown) => {
        if (controller.signal.aborted) return
        setLoadState({
          key: requestKey,
          data: null,
          error: requestError instanceof AnalysisHistoryApiError ? requestError.message : 'Saved analyses could not be loaded.',
        })
      })
    return () => controller.abort()
  }, [page, requestKey])

  const currentState = loadState?.key === requestKey ? loadState : null
  const data = currentState?.data ?? null
  const error = currentState?.error ?? null
  const loading = currentState === null

  function setPage(nextPage: number) {
    const next = new URLSearchParams(searchParams)
    if (nextPage <= 1) next.delete('page')
    else next.set('page', String(nextPage))
    setSearchParams(next)
  }

  async function confirmDelete() {
    if (!selected || deletePending) return
    setDeletePending(true)
    setDeleteError(null)
    const deletedId = selected.id
    try {
      await deleteSavedAnalysis(deletedId)
      if (result?.saved_analysis?.id === deletedId) clearAnalysis()
      setSuccessMessage(`Deleted “${selected.job_title?.trim() || 'Untitled role'}”.`)
      setSelected(null)
      if (page > 1 && data?.items.length === 1) setPage(page - 1)
      else setReloadVersion((value) => value + 1)
    } catch (requestError: unknown) {
      setDeleteError(requestError instanceof AnalysisHistoryApiError ? requestError.message : 'The saved analysis could not be deleted. Please try again.')
    } finally {
      setDeletePending(false)
    }
  }

  return (
    <section className="grid gap-6" aria-labelledby="history-heading">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div><p className="text-sm font-medium text-accent">Your workspace</p><h1 id="history-heading" className="mt-2 text-2xl font-semibold tracking-tight text-heading sm:text-3xl">Analysis history</h1><p className="mt-2 text-sm leading-6 text-secondary">Saved reports stay available with their original scoring version.</p></div>
        <Link to="/analyze" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-control bg-primary px-4 text-sm font-semibold text-white hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"><FilePlus2 aria-hidden="true" className="size-4" />New analysis</Link>
      </header>

      {error && <Alert variant="error" title="Could not load analysis history"><span>{error}</span><span className="mt-2 block"><Button variant="outline" size="small" onClick={() => setReloadVersion((value) => value + 1)}>Try again</Button></span></Alert>}
      {successMessage && <Alert variant="success" title="Analysis deleted" onDismiss={() => setSuccessMessage(null)}>{successMessage}</Alert>}
      <Card>
        <CardContent className="p-0">
          {loading ? <div role="status" className="flex min-h-56 items-center justify-center gap-3 text-sm text-secondary"><Spinner size="small" />Loading saved analyses…</div>
            : error ? <p className="p-6 text-sm text-secondary">Retry to load your analysis history.</p>
              : !data?.items.length ? <div className="grid min-h-64 justify-items-center content-center gap-3 px-5 py-12 text-center"><span className="grid size-12 place-items-center rounded-full bg-subtle text-secondary"><History aria-hidden="true" className="size-5" /></span><h2 className="text-base font-semibold text-heading">No saved analyses</h2><p className="max-w-sm text-sm leading-6 text-secondary">Choose “Save this analysis to my history” when submitting a new comparison to keep a report here.</p><Link to="/analyze" className="mt-1 inline-flex min-h-10 items-center gap-2 rounded-control border border-border px-3.5 text-sm font-medium text-heading hover:bg-subtle"><FilePlus2 aria-hidden="true" className="size-4" />Start a new analysis</Link></div>
                : <>
                  <div className="hidden overflow-x-auto md:block"><table className="w-full border-collapse text-left"><caption className="sr-only">Saved analyses for your account</caption><thead className="bg-subtle/60 text-xs font-semibold uppercase tracking-wide text-muted"><tr><th scope="col" className="px-5 py-3">Job</th><th scope="col" className="px-4 py-3">Match</th><th scope="col" className="px-4 py-3">Required coverage</th><th scope="col" className="px-4 py-3">Preferred coverage</th><th scope="col" className="px-4 py-3">Created</th><th scope="col" className="px-5 py-3"><span className="sr-only">Actions</span></th></tr></thead><tbody className="divide-y divide-border">{data.items.map((item) => <tr key={item.id} className="align-middle"><th scope="row" className="max-w-64 break-words px-5 py-4 text-sm font-medium text-heading">{item.job_title?.trim() || 'Untitled role'}</th><td className="px-4 py-4 text-sm tabular-nums text-heading">{metric(item.overall_match_score)}</td><td className="px-4 py-4 text-sm tabular-nums text-secondary">{metric(item.required_skill_coverage)}</td><td className="px-4 py-4 text-sm tabular-nums text-secondary">{metric(item.preferred_skill_coverage)}</td><td className="whitespace-nowrap px-4 py-4 text-sm text-secondary">{formatDate(item.created_at)}</td><td className="px-5 py-4"><div className="flex justify-end gap-2"><OpenLink id={item.id} title={item.job_title?.trim() || 'Untitled role'} /><DeleteButton title={item.job_title?.trim() || 'Untitled role'} onClick={() => { setSelected(item); setDeleteError(null) }} /></div></td></tr>)}</tbody></table></div>
                  <ul className="divide-y divide-border md:hidden">{data.items.map((item) => { const title = item.job_title?.trim() || 'Untitled role'; return <li key={item.id} className="grid gap-3 p-4"><div className="min-w-0"><h2 className="break-words text-sm font-semibold text-heading">{title}</h2><p className="mt-1 text-xs text-secondary">{formatDate(item.created_at)}</p></div><dl className="grid grid-cols-3 gap-2"><CompactMetric label="Match" value={metric(item.overall_match_score)} /><CompactMetric label="Required" value={metric(item.required_skill_coverage)} /><CompactMetric label="Preferred" value={metric(item.preferred_skill_coverage)} /></dl><div className="flex justify-end gap-2"><OpenLink id={item.id} title={title} /><DeleteButton title={title} onClick={() => { setSelected(item); setDeleteError(null) }} /></div></li> })}</ul>
                </>}
        </CardContent>
      </Card>
      {data && data.total_pages > 0 && <nav aria-label="Analysis history pages" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-secondary">Page {data.page} of {data.total_pages} · {data.total_items} saved {data.total_items === 1 ? 'analysis' : 'analyses'}</p><div className="flex gap-2"><Button variant="outline" disabled={!data.has_previous || loading} onClick={() => setPage(page - 1)} icon={<ArrowLeft aria-hidden="true" className="size-4" />}>Previous</Button><Button variant="outline" disabled={!data.has_next || loading} onClick={() => setPage(page + 1)} trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />}>Next</Button></div></nav>}

      {selected && <DeleteAnalysisDialog jobTitle={selected.job_title?.trim() || 'Untitled role'} pending={deletePending} error={deleteError} onCancel={() => { if (!deletePending) setSelected(null) }} onConfirm={() => { void confirmDelete() }} />}
    </section>
  )
}

function OpenLink({ id, title }: { id: string; title: string }) {
  return <Link to={`/history/${encodeURIComponent(id)}`} aria-label={`Open saved analysis: ${title}`} className="inline-flex min-h-10 items-center gap-1.5 rounded-control border border-border px-3 text-sm font-medium text-heading hover:bg-subtle focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">Open<ArrowRight aria-hidden="true" className="size-4" /></Link>
}

function DeleteButton({ title, onClick }: { title: string; onClick: () => void }) {
  return <button type="button" onClick={onClick} aria-label={`Delete saved analysis: ${title}`} className="inline-flex min-h-10 items-center gap-1.5 rounded-control px-3 text-sm font-medium text-error hover:bg-error-background focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-error"><Trash2 aria-hidden="true" className="size-4" /><span className="sr-only sm:not-sr-only">Delete</span></button>
}

function CompactMetric({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0 rounded-control bg-subtle/60 px-2.5 py-2"><dt className="text-[11px] text-secondary">{label}</dt><dd className="mt-1 break-words text-xs font-semibold tabular-nums text-heading">{value}</dd></div>
}
