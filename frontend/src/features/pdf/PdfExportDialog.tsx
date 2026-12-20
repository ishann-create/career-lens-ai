import { useId, useMemo, useRef, useState, useEffect } from 'react'
import { Button, Card, CardContent } from '../../components/ui'
import type { MatchResultData } from '../../types/match'
import type { PdfRecommendationOption } from './pdfTypes'
import { downloadAnalysisPdf, PdfDownloadError, type PdfDownloadStage } from './downloadAnalysisPdf'

interface PdfExportDialogProps {
  result: MatchResultData
  analysisCreatedAt?: string
  recommendationOptions?: PdfRecommendationOption[]
  onClose: () => void
}

function percentage(value: number | null): string {
  return value === null ? 'Not available' : `${value.toFixed(1)}%`
}

function stageMessage(stage: PdfDownloadStage): string {
  const messages: Record<PdfDownloadStage, string> = {
    loading_renderer: 'Loading the PDF renderer',
    rendering_document: 'Rendering the analysis report',
    validating_blob: 'Checking the generated PDF',
    creating_download_url: 'Preparing the download',
    triggering_browser_download: 'Starting the browser download',
    automatic_download_blocked: 'Preparing a manual download link',
    manual_download_ready: 'Preparing the manual download link',
  }
  return messages[stage]
}

export function PdfExportDialog({
  result,
  analysisCreatedAt,
  recommendationOptions = [],
  onClose,
}: PdfExportDialogProps) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const busyRef = useRef(false)
  const mountedRef = useRef(false)
  const downloadUrlRef = useRef<string | null>(null)
  const [includeRecommendations, setIncludeRecommendations] = useState(false)
  const [selectedRecommendationId, setSelectedRecommendationId] = useState(recommendationOptions[0]?.id ?? '')
  const [generating, setGenerating] = useState(false)
  const [generationStage, setGenerationStage] = useState<PdfDownloadStage>('loading_renderer')
  const [downloadUrl, setDownloadUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [complete, setComplete] = useState(false)
  const selectedRecommendation = useMemo(
    () => recommendationOptions.find((item) => item.id === selectedRecommendationId) ?? recommendationOptions[0],
    [recommendationOptions, selectedRecommendationId],
  )

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    mountedRef.current = true
    if (!dialog.open) dialog.showModal()
    return () => {
      mountedRef.current = false
      if (dialog.open) dialog.close()
      if (downloadUrlRef.current) URL.revokeObjectURL(downloadUrlRef.current)
      downloadUrlRef.current = null
    }
  }, [])

  async function generate() {
    if (busyRef.current) return
    busyRef.current = true
    setGenerating(true)
    setGenerationStage('loading_renderer')
    setError(null)
    setComplete(false)
    if (downloadUrlRef.current) URL.revokeObjectURL(downloadUrlRef.current)
    downloadUrlRef.current = null
    setDownloadUrl(null)
    try {
      const artifact = await downloadAnalysisPdf({
        result,
        analysisCreatedAt,
        generatedAt: new Date().toISOString(),
        recommendation: includeRecommendations ? selectedRecommendation : undefined,
      }, (stage, errorClass) => {
        setGenerationStage(stage)
        if (import.meta.env.DEV) console.debug('[CareerLens PDF]', { stage, ...(errorClass ? { errorClass } : {}) })
      })
      downloadUrlRef.current = artifact.url
      setDownloadUrl(artifact.url)
      if (mountedRef.current) setComplete(true)
    } catch (error: unknown) {
      if (import.meta.env.DEV) {
        const failureStage = error instanceof PdfDownloadError ? error.stage : 'unknown'
        const errorClass = error instanceof PdfDownloadError && error.cause instanceof Error
          ? error.cause.name
          : error instanceof Error ? error.name : 'UnknownError'
        console.error('[CareerLens PDF] generation failed', { stage: failureStage, errorClass })
      }
      if (mountedRef.current) setError('The PDF could not be created. Your analysis is unchanged; try the download again.')
    } finally {
      busyRef.current = false
      if (mountedRef.current) setGenerating(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="pdf-export-dialog m-auto max-h-[min(90dvh,48rem)] w-[calc(100%-2rem)] max-w-xl overflow-y-auto rounded-card border border-border bg-white p-0 text-heading shadow-xl backdrop:bg-slate-950/40"
      onCancel={(event) => {
        event.preventDefault()
        if (!generating) onClose()
      }}
      onClose={(event) => {
  if (!event.currentTarget.open && mountedRef.current) {
    onClose()
  }
}}
    >
      <div className="grid gap-5 p-5 sm:p-6">
        <header>
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-emerald-800">CareerLens AI</p>
          <h2 id={titleId} className="mt-2 text-xl font-semibold tracking-tight">Download analysis report</h2>
          <p className="mt-1 text-sm leading-6 text-secondary">Create a searchable PDF in this browser. Nothing is sent to a document service.</p>
        </header>

        <Card className="border-border shadow-none">
          <CardContent className="grid gap-3 p-4">
            <div>
              <p className="text-xs text-muted">Target role</p>
              <p className="mt-1 break-words text-sm font-semibold">{result.job_title?.trim() || 'Untitled role'}</p>
            </div>
            <dl className="grid grid-cols-2 gap-3 border-t border-border pt-3 sm:grid-cols-3">
              <Summary label="Estimated match" value={percentage(result.overall_score)} />
              <Summary label="Required coverage" value={percentage(result.required_skill_coverage)} />
              <Summary label="Preferred coverage" value={percentage(result.preferred_skill_coverage)} />
              <Summary label="Matched required" value={String(result.matched_required_skills.length)} />
              <Summary label="Missing required" value={String(result.missing_required_skills.length)} />
              <Summary label="Matched preferred" value={String(result.matched_preferred_skills.length)} />
              <Summary label="Missing preferred" value={String(result.missing_preferred_skills.length)} />
            </dl>
            <p className="border-t border-border pt-3 text-xs leading-5 text-secondary">The PDF also includes the skill gap notes and scoring details available in this analysis.</p>
          </CardContent>
        </Card>

        <fieldset className="grid gap-3" disabled={recommendationOptions.length === 0 || generating}>
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4 accent-emerald-800"
              checked={includeRecommendations}
              onChange={(event) => setIncludeRecommendations(event.currentTarget.checked)}
              disabled={recommendationOptions.length === 0 || generating}
            />
            <span>
              <span className="block font-medium">Include career recommendations</span>
              <span className="mt-0.5 block text-xs leading-5 text-secondary">
                {recommendationOptions.length > 0
                  ? 'Optional. Choose whether to add guidance generated for this analysis.'
                  : 'No recommendations are available for this analysis.'}
              </span>
            </span>
          </label>
          {includeRecommendations && recommendationOptions.length > 1 && (
            <label className="grid gap-1.5 text-xs font-medium text-secondary">
              Recommendation version
              <select
                className="min-h-10 rounded-control border border-border bg-white px-3 text-sm text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                value={selectedRecommendation?.id ?? ''}
                onChange={(event) => setSelectedRecommendationId(event.currentTarget.value)}
              >
                {recommendationOptions.map((option) => (
                  <option key={option.id} value={option.id}>{option.label}</option>
                ))}
              </select>
            </label>
          )}
          {includeRecommendations && selectedRecommendation && (
            <p className="rounded-control bg-subtle/60 px-3 py-2 text-xs leading-5 text-secondary">
                Included guidance is labeled {selectedRecommendation.recommendations.available && selectedRecommendation.recommendations.source !== 'rule_based_fallback' ? `AI-generated by ${selectedRecommendation.recommendations.source === 'groq' ? 'Groq' : 'Ollama'}` : 'rule-based'}.
            </p>
          )}
        </fieldset>

        <p className="text-xs leading-5 text-secondary">The score is an estimate of resume and job-description alignment. It is not an official ATS score or a hiring prediction.</p>
        {error && <p role="alert" className="rounded-control border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        {complete && <div role="status" aria-live="polite" className="grid gap-2 rounded-control border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900"><p>Your PDF is ready.</p>{downloadUrl && <a href={downloadUrl} download className="w-fit font-semibold underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-800">If the automatic download did not start, download the PDF</a>}</div>}
        {generating && <p role="status" aria-live="polite" className="text-sm text-secondary">Generating PDF: {stageMessage(generationStage)}…</p>}

        <footer className="flex flex-col-reverse gap-2 border-t border-border pt-4 sm:flex-row sm:justify-end">
          <Button variant="outline" disabled={generating} onClick={onClose}>Cancel</Button>
          <Button loading={generating} disabled={generating} onClick={() => void generate()}>
            {generating ? 'Generating report' : complete ? 'Download again' : 'Download report'}
          </Button>
        </footer>
      </div>
    </dialog>
  )
}

function Summary({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 break-words text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  )
}
