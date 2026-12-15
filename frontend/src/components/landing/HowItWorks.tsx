import { Container } from '../ui'

const steps = [
  { number: '01', title: 'Upload your resume', description: 'Choose a PDF or DOCX file.' },
  { number: '02', title: 'Add a job description', description: 'Paste the requirements of a role you are interested in.' },
  { number: '03', title: 'Explore your results', description: 'Review matching skills, gaps and suggested next steps.' },
]

export function HowItWorks() {
  return (
    <section id="how-it-works" aria-labelledby="how-heading" className="scroll-mt-24 py-14 sm:py-16">
      <Container>
        <div className="mb-8 sm:mb-10">
          <h2 id="how-heading" className="text-2xl font-medium tracking-tight sm:text-[28px]">A clearer process, in three steps.</h2>
          <p className="mt-2 text-sm text-secondary">Start with the materials you already have.</p>
        </div>
        <ol className="grid border-y border-border md:grid-cols-3">
          {steps.map((step, index) => (
            <li key={step.number} className={`py-5 md:py-6 ${index > 0 ? 'border-t border-border md:border-l md:border-t-0 md:pl-6' : 'md:pr-6'} ${index < steps.length - 1 ? 'md:pr-6' : ''}`}>
              <span className="font-mono text-xs text-accent">{step.number}</span>
              <h3 className="mt-3 text-sm font-medium">{step.title}</h3>
              <p className="mt-1 text-sm leading-6 text-secondary">{step.description}</p>
            </li>
          ))}
        </ol>
      </Container>
    </section>
  )
}
