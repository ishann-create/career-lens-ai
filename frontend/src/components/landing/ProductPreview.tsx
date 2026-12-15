import { useRef, useState, type KeyboardEvent } from 'react'
import { Check, CircleHelp, FileText, Lightbulb } from 'lucide-react'
import { Badge, Card, ProgressBar } from '../ui'

type PreviewTab = 'overview' | 'skills' | 'recommendations'

const tabs: { id: PreviewTab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'skills', label: 'Skills' },
  { id: 'recommendations', label: 'Recommendations' },
]

const requiredMatched = ['Python', 'FastAPI', 'REST APIs', 'SQL']
const preferredMatched = ['Git', 'Pytest', 'Linux', 'CI/CD']

function SkillList({ skills, variant }: { skills: string[]; variant: 'success' | 'neutral' }) {
  return <ul className="flex flex-wrap gap-2" aria-label={variant === 'success' ? 'Matched skills' : 'Skills to explore'}>
    {skills.map((skill) => <li key={skill}><Badge variant={variant}>{variant === 'success' && <Check aria-hidden="true" className="mr-1 size-3" />}{skill}</Badge></li>)}
  </ul>
}

function OverviewPanel() {
  return (
    <div className="grid gap-6 lg:grid-cols-[0.72fr_1.28fr]">
      <div className="rounded-panel bg-subtle p-4 sm:p-5">
        <div className="flex items-baseline gap-1">
          <span className="text-3xl font-semibold tracking-tight tabular-nums">84</span><span className="text-sm text-muted">%</span>
        </div>
        <div className="mt-1">
          <p className="text-sm font-medium text-heading">Overall match</p>
          <p className="mt-1 text-xs leading-5 text-muted">Illustrative alignment score based on sample data.</p>
        </div>
        <ProgressBar className="mt-4" label="Overall match score" value={84} color="success" />
      </div>
      <div className="grid content-center gap-4 sm:grid-cols-2">
        <ProgressBar label="Required coverage" value={80} showPercentage color="success" />
        <ProgressBar label="Preferred coverage" value={80} showPercentage color="primary" />
        <div className="flex items-center justify-between gap-4 border-t border-border pt-3 sm:col-span-2">
          <span className="flex items-center gap-1.5 text-xs text-secondary"><CircleHelp aria-hidden="true" className="size-3.5" /> Semantic similarity</span>
          <span className="text-sm font-medium tabular-nums">96%</span>
        </div>
      </div>
      <div className="space-y-2 lg:col-span-2">
        <p className="text-xs font-medium text-muted">Matched skills</p>
        <SkillList skills={[...requiredMatched, ...preferredMatched]} variant="success" />
      </div>
      <div className="space-y-2 lg:col-span-2">
        <p className="text-xs font-medium text-muted">Skills to explore</p>
        <SkillList skills={['Docker', 'Redis']} variant="neutral" />
      </div>
    </div>
  )
}

function SkillsPanel() {
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="space-y-4">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="text-sm font-medium">Required skills</h3>
          <span className="text-xs tabular-nums text-muted">4 of 5 matched</span>
        </div>
        <ProgressBar label="Required coverage" value={80} showPercentage color="success" />
        <SkillList skills={requiredMatched} variant="success" />
        <SkillList skills={['Docker']} variant="neutral" />
      </div>
      <div className="space-y-4 border-t border-border pt-5 md:border-l md:border-t-0 md:pl-6 md:pt-0">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="text-sm font-medium">Preferred skills</h3>
          <span className="text-xs tabular-nums text-muted">4 of 5 matched</span>
        </div>
        <ProgressBar label="Preferred coverage" value={80} showPercentage color="primary" />
        <SkillList skills={preferredMatched} variant="success" />
        <SkillList skills={['Redis']} variant="neutral" />
      </div>
      <p className="text-xs leading-5 text-muted md:col-span-2">Skill labels are examples for this preview. A missing label means it was not detected in the sample resume.</p>
    </div>
  )
}

function RecommendationsPanel() {
  return (
    <div className="grid gap-5 md:grid-cols-[auto_1fr]">
      <div className="hidden size-10 place-items-center rounded-lg bg-accent-background text-accent md:grid"><Lightbulb aria-hidden="true" className="size-5" /></div>
      <div>
        <Badge variant="success">Suggested next action</Badge>
        <h3 className="mt-3 text-base font-medium tracking-tight">Practice Docker with a small API project</h3>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Containerize a simple FastAPI service, connect it to a local database, and document how to run both services together.</p>
        <ul className="mt-4 space-y-2 text-sm text-secondary">
          <li className="flex gap-2"><span className="text-accent">01</span> Add a Dockerfile for the API.</li>
          <li className="flex gap-2"><span className="text-accent">02</span> Configure the app and database with Compose.</li>
          <li className="flex gap-2"><span className="text-accent">03</span> Write down one health check and recovery step.</li>
        </ul>
      </div>
    </div>
  )
}

interface ProductPreviewProps {
  className?: string
}

export function ProductPreview({ className }: ProductPreviewProps) {
  const [activeTab, setActiveTab] = useState<PreviewTab>('overview')
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, currentIndex: number) {
    let nextIndex: number | undefined
    if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % tabs.length
    if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + tabs.length) % tabs.length
    if (event.key === 'Home') nextIndex = 0
    if (event.key === 'End') nextIndex = tabs.length - 1
    if (nextIndex === undefined) return

    event.preventDefault()
    setActiveTab(tabs[nextIndex].id)
    tabRefs.current[nextIndex]?.focus()
  }

  return (
    <section id="product-preview" aria-labelledby="preview-heading" className={className}>
      <div className="mx-auto max-w-5xl">
        <Card className="overflow-hidden shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border px-4 py-4 sm:px-6 sm:py-5">
            <div className="flex items-start gap-3">
              <FileText aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-muted" strokeWidth={1.7} />
              <div>
                <h2 id="preview-heading" className="text-sm font-semibold tracking-tight sm:text-base">Resume analysis</h2>
                <p className="mt-1 text-xs text-muted">Python Backend Developer</p>
              </div>
            </div>
            <Badge variant="neutral">Example data · Not an actual analysis</Badge>
          </div>

          <div role="tablist" aria-label="Example analysis views" className="flex gap-5 overflow-x-auto border-b border-border px-4 sm:px-6">
            {tabs.map((tab, index) => (
              <button
                key={tab.id}
                ref={(element) => { tabRefs.current[index] = element }}
                id={`preview-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={activeTab === tab.id}
                aria-controls={`preview-panel-${tab.id}`}
                tabIndex={activeTab === tab.id ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                onKeyDown={(event) => handleTabKeyDown(event, index)}
                className={`relative min-h-11 shrink-0 border-b-2 px-0.5 text-xs font-medium transition-colors duration-ui focus-visible:outline-offset-[-2px] sm:text-sm ${activeTab === tab.id ? 'border-heading text-heading' : 'border-transparent text-muted hover:text-heading'}`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {tabs.map((tab) => (
            <div
              key={tab.id}
              id={`preview-panel-${tab.id}`}
              role="tabpanel"
              aria-labelledby={`preview-tab-${tab.id}`}
              tabIndex={0}
              hidden={activeTab !== tab.id}
              className="min-h-[17rem] p-4 focus-visible:outline-offset-[-3px] sm:p-6 lg:p-7"
            >
              {tab.id === 'overview' && <OverviewPanel />}
              {tab.id === 'skills' && <SkillsPanel />}
              {tab.id === 'recommendations' && <RecommendationsPanel />}
            </div>
          ))}

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-subtle/50 px-4 py-3 sm:px-6">
            <p className="text-[11px] leading-5 text-muted">Illustrative scores use the documented 60% required, 15% preferred, 25% semantic weighting.</p>
          </div>
        </Card>
      </div>
    </section>
  )
}
