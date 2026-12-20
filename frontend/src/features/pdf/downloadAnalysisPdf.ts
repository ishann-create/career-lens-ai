import { createElement } from 'react'
import type { DocumentProps } from '@react-pdf/renderer'
import type { ReactElement } from 'react'
import type { AnalysisPdfReport } from './pdfTypes'

export type PdfDownloadStage =
  | 'loading_renderer'
  | 'rendering_document'
  | 'validating_blob'
  | 'creating_download_url'
  | 'triggering_browser_download'
  | 'automatic_download_blocked'
  | 'manual_download_ready'

export interface PdfDownloadArtifact {
  url: string
  filename: string
  size: number
  automaticDownloadStarted: boolean
}

export class PdfDownloadError extends Error {
  readonly stage: PdfDownloadStage

  constructor(stage: PdfDownloadStage, cause: unknown) {
    super('The analysis PDF could not be generated.', { cause })
    this.name = 'PdfDownloadError'
    this.stage = stage
  }
}

/** Render an allowlisted report locally and keep its URL for a manual fallback link. */
export async function downloadAnalysisPdf(
  report: AnalysisPdfReport,
  onStage?: (stage: PdfDownloadStage, errorClass?: string) => void,
): Promise<PdfDownloadArtifact> {
  let stage: PdfDownloadStage = 'loading_renderer'
  try {
    onStage?.(stage)
    const [{ pdf }, { AnalysisPdfDocument }, { buildPdfFilename }] = await Promise.all([
      import('@react-pdf/renderer'),
      import('./AnalysisPdfDocument'),
      import('./pdfFilename'),
    ])

    stage = 'rendering_document'
    onStage?.(stage)
    const pdfDocument = createElement(AnalysisPdfDocument, { report }) as unknown as ReactElement<DocumentProps>
    const blob = await pdf(pdfDocument).toBlob()

    stage = 'validating_blob'
    onStage?.(stage)
    if (blob.size === 0) throw new Error('The PDF renderer returned an empty document.')
    const signature = await blob.slice(0, 5).text()
    if (signature !== '%PDF-') throw new Error('The generated document is not a valid PDF.')

    stage = 'creating_download_url'
    onStage?.(stage)
    const url = URL.createObjectURL(blob)
    const filename = buildPdfFilename(report.result.job_title, report.generatedAt)
    let automaticUrl: string
    try {
      automaticUrl = URL.createObjectURL(blob)
    } catch (error: unknown) {
      URL.revokeObjectURL(url)
      throw error
    }

    stage = 'triggering_browser_download'
    onStage?.(stage)
    let automaticDownloadStarted = false
    let automaticUrlScheduledForRevocation = false
    try {
      const link = document.createElement('a')
      link.href = automaticUrl
      link.download = filename
      link.style.position = 'fixed'
      link.style.left = '-10000px'
      link.setAttribute('aria-hidden', 'true')
      document.body.append(link)
      try {
        link.click()
        automaticDownloadStarted = true
      } finally {
        link.remove()
        // The dialog's separate fallback URL stays valid until it closes.
        window.setTimeout(() => URL.revokeObjectURL(automaticUrl), 60_000)
        automaticUrlScheduledForRevocation = true
      }
    } catch (error: unknown) {
      // The dialog retains the Blob URL and exposes a normal user-activated link.
      automaticDownloadStarted = false
      if (!automaticUrlScheduledForRevocation) {
        window.setTimeout(() => URL.revokeObjectURL(automaticUrl), 60_000)
      }
      stage = 'automatic_download_blocked'
      onStage?.(stage, error instanceof Error ? error.name : 'UnknownError')
    }

    stage = 'manual_download_ready'
    onStage?.(stage)
    return { url, filename, size: blob.size, automaticDownloadStarted }
  } catch (error: unknown) {
    throw new PdfDownloadError(stage, error)
  }
}
