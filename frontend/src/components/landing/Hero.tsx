import { ArrowRight } from 'lucide-react'
import { Button, Container } from '../ui'

interface HeroProps {
  onStartAnalysis: () => void
}

export function Hero({ onStartAnalysis }: HeroProps) {
  return (
    <section aria-labelledby="hero-heading" className="pb-8 pt-14 sm:pb-10 sm:pt-16 lg:pb-12 lg:pt-[4.5rem]">
      <Container className="text-center">
        <h1 id="hero-heading" className="mx-auto max-w-5xl text-[clamp(2.25rem,5.4vw,4.25rem)] font-medium leading-[1.07] tracking-[-0.055em] text-heading">
          Your resume, understood.
          <br className="hidden sm:block" />{' '}
          <span className="text-muted">Your next move, clearer.</span>
        </h1>
        <p className="mx-auto mt-5 max-w-2xl text-[15px] leading-7 text-secondary sm:text-base">
          Compare your resume with a job description, discover missing skills and prepare for your next interview.
        </p>
        <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
          <Button size="large" className="min-h-11" trailingIcon={<ArrowRight aria-hidden="true" className="size-4" />} onClick={onStartAnalysis}>
            Analyze my resume
          </Button>
          <Button size="large" variant="secondary" className="min-h-11" onClick={() => document.getElementById('product-preview')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}>
            View example
          </Button>
        </div>
        <p className="mt-4 text-xs text-muted">PDF and DOCX supported <span aria-hidden="true">·</span> Up to 5 MB</p>
      </Container>
    </section>
  )
}
