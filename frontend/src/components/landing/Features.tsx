import { BriefcaseBusiness, FileSearch2, MessageSquareText, Route } from 'lucide-react'
import { Container } from '../ui'

const features = [
  { icon: FileSearch2, title: 'Resume analysis', description: 'Extract skills and useful information from your resume.' },
  { icon: BriefcaseBusiness, title: 'Job matching', description: 'Compare your experience with the requirements of a role.' },
  { icon: Route, title: 'Career recommendations', description: 'Find learning priorities and practical project ideas.' },
  { icon: MessageSquareText, title: 'Interview preparation', description: 'Practice questions shaped around the role and your skills.' },
]

export function Features() {
  return (
    <section id="features" aria-labelledby="features-heading" className="scroll-mt-24 border-y border-border bg-white py-14 sm:py-16">
      <Container>
        <div className="mb-8 flex flex-col gap-2 sm:mb-10 sm:flex-row sm:items-end sm:justify-between">
          <h2 id="features-heading" className="text-2xl font-medium tracking-tight sm:text-[28px]">Everything you need to prepare.</h2>
          <p className="max-w-md text-sm leading-6 text-secondary">Practical tools to help you understand fit and choose a next step.</p>
        </div>
        <div className="grid sm:grid-cols-2">
          {features.map(({ icon: Icon, title, description }, index) => (
            <article key={title} className={`flex gap-4 py-5 ${index % 2 === 1 ? 'sm:pl-7' : 'sm:pr-7'} ${index > 1 ? 'border-t border-border' : ''} ${index % 2 === 1 ? 'sm:border-l sm:border-border' : ''}`}>
              <Icon aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-secondary" strokeWidth={1.7} />
              <div>
                <h3 className="text-sm font-medium text-heading">{title}</h3>
                <p className="mt-1 text-sm leading-6 text-secondary">{description}</p>
              </div>
            </article>
          ))}
        </div>
      </Container>
    </section>
  )
}
