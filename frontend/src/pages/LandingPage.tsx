import { useEffect, useRef, useState } from 'react'
import { ArrowRight, X } from 'lucide-react'
import { FinalCTA } from '../components/landing/FinalCTA'
import { Features } from '../components/landing/Features'
import { Hero } from '../components/landing/Hero'
import { HowItWorks } from '../components/landing/HowItWorks'
import { ProductPreview } from '../components/landing/ProductPreview'
import { Footer } from '../components/layout/Footer'
import { Navbar } from '../components/layout/Navbar'
import { Button } from '../components/ui'

function LandingPage() {
  const [dialogOpen, setDialogOpen] = useState(false)
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    if (dialogOpen && !dialog.open) dialog.showModal()
    if (!dialogOpen && dialog.open) dialog.close()
  }, [dialogOpen])

  function openAnalysisDialog() {
    setDialogOpen(true)
  }

  function closeAnalysisDialog() {
    dialogRef.current?.close()
    setDialogOpen(false)
  }

  function closeAndViewExample() {
    closeAnalysisDialog()
    window.requestAnimationFrame(() => {
      document.getElementById('product-preview')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    })
  }

  return (
    <div id="top" className="min-h-screen bg-background text-heading">
      <Navbar onStartAnalysis={openAnalysisDialog} />
      <main>
        <Hero onStartAnalysis={openAnalysisDialog} />
        <ProductPreview className="px-4 pb-14 sm:px-6 sm:pb-16" />
        <Features />
        <HowItWorks />
        <FinalCTA onStartAnalysis={openAnalysisDialog} />
      </main>
      <Footer />

      <dialog
        ref={dialogRef}
        aria-labelledby="upload-dialog-heading"
        onCancel={() => setDialogOpen(false)}
        onClose={() => setDialogOpen(false)}
        className="fixed inset-0 m-auto w-[calc(100%-2rem)] max-w-md rounded-panel border border-border bg-white p-0 text-heading shadow-popover backdrop:bg-zinc-950/30"
      >
        <div className="p-5 sm:p-6">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-xs font-medium text-muted">CareerLens AI</p>
              <h2 id="upload-dialog-heading" className="mt-1 text-lg font-semibold tracking-tight">Resume analysis is coming next</h2>
            </div>
            <button
              type="button"
              autoFocus
              onClick={closeAnalysisDialog}
              aria-label="Close dialog"
              className="grid size-9 shrink-0 place-items-center rounded-control text-secondary hover:bg-subtle hover:text-heading"
            >
              <X aria-hidden="true" className="size-4" />
            </button>
          </div>
          <p className="mt-3 text-sm leading-6 text-secondary">
            Resume upload will be available in the next development stage. This preview does not upload or analyze a file.
          </p>
          <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <Button variant="secondary" onClick={closeAnalysisDialog}>Close</Button>
            <Button trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />} onClick={closeAndViewExample}>View example</Button>
          </div>
        </div>
      </dialog>
    </div>
  )
}

export default LandingPage
