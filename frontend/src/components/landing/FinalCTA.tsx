import { ArrowRight } from 'lucide-react'
import { Button, Container } from '../ui'

interface FinalCTAProps {
  onStartAnalysis: () => void
}

export function FinalCTA({ onStartAnalysis }: FinalCTAProps) {
  return (
    <section aria-labelledby="final-cta-heading" className="border-t border-border bg-white py-12 sm:py-14">
      <Container className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 id="final-cta-heading" className="text-2xl font-medium tracking-tight">Ready for your next role?</h2>
          <p className="mt-2 text-sm text-secondary">See how your resume matches the opportunity.</p>
        </div>
        <Button size="large" trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />} onClick={onStartAnalysis}>Analyze my resume</Button>
      </Container>
    </section>
  )
}
