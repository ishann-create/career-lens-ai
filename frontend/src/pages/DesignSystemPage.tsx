import { useState } from 'react'
import { ArrowRight, Check, FileText } from 'lucide-react'
import { Logo } from '../components/layout/Logo'
import {
  Alert,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Container,
  Input,
  ProgressBar,
  Spinner,
  Textarea,
} from '../components/ui'

const palette = [
  { name: 'Background', hex: '#FAFAF9', className: 'bg-background' },
  { name: 'Surface', hex: '#FFFFFF', className: 'bg-white' },
  { name: 'Primary', hex: '#18181B', className: 'bg-primary' },
  { name: 'Primary hover', hex: '#27272A', className: 'bg-primary-hover' },
  { name: 'Body text', hex: '#52525B', className: 'bg-secondary' },
  { name: 'Muted text', hex: '#71717A', className: 'bg-muted' },
  { name: 'Border', hex: '#E4E4E7', className: 'bg-border' },
  { name: 'Subtle', hex: '#F4F4F5', className: 'bg-subtle' },
  { name: 'Accent', hex: '#047857', className: 'bg-accent' },
  { name: 'Success', hex: '#166534', className: 'bg-success' },
  { name: 'Warning', hex: '#A16207', className: 'bg-warning' },
  { name: 'Error', hex: '#B91C1C', className: 'bg-error' },
]

const navigation = [
  ['Foundations', '#foundations'],
  ['Typography', '#typography'],
  ['Components', '#components'],
  ['Product preview', '#product-preview'],
]

function SectionTitle({ title, description }: { title: string; description?: string }) {
  return (
    <div className="mb-5 flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
      <h2 className="text-xl font-semibold tracking-tight text-heading sm:text-2xl">{title}</h2>
      {description && <p className="max-w-xl text-sm leading-5 text-secondary">{description}</p>}
    </div>
  )
}

function DesignSystemPage() {
  const [email, setEmail] = useState('')
  const [notes, setNotes] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [interactionComplete, setInteractionComplete] = useState(false)
  const [showSuccess, setShowSuccess] = useState(true)
  const [showInfo, setShowInfo] = useState(true)

  function runInteraction() {
    setIsLoading(true)
    setInteractionComplete(false)
    window.setTimeout(() => {
      setIsLoading(false)
      setInteractionComplete(true)
    }, 800)
  }

  return (
    <div className="min-h-screen bg-background text-heading">
      <header className="sticky top-0 z-10 border-b border-border bg-white">
        <Container className="flex min-h-16 flex-wrap items-center justify-between gap-x-8 gap-y-2 py-2">
          <Logo />
          <nav aria-label="Design system sections" className="flex max-w-full flex-wrap items-center gap-x-5 gap-y-1">
            {navigation.map(([label, href]) => (
              <a key={href} href={href} className="rounded-sm py-2 text-xs font-medium text-secondary transition-colors duration-ui hover:text-heading focus-visible:text-heading sm:text-sm">
                {label}
              </a>
            ))}
          </nav>
        </Container>
      </header>

      <main id="main-content" tabIndex={-1}>
        <Container className="max-w-6xl pb-16">
          <div className="border-b border-border py-10 sm:py-12">
            <p className="text-xs font-medium uppercase tracking-[0.12em] text-muted">CareerLens AI · Interface standards</p>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight text-heading sm:text-4xl">Design system</h1>
            <p className="mt-2 text-sm leading-6 text-secondary sm:text-base">Foundations and components for CareerLens AI.</p>
          </div>

          <section id="foundations" className="scroll-mt-24 border-b border-border py-9 sm:py-10">
            <SectionTitle title="Foundations" description="Neutral surfaces and semantic colors keep attention on career insights." />
            <div className="grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
              {palette.map((color) => (
                <div key={color.name} className="min-w-0">
                  <div className={`h-11 rounded-md border border-black/5 ${color.className}`} aria-hidden="true" />
                  <p className="mt-2 truncate text-xs font-medium text-heading">{color.name}</p>
                  <p className="mt-0.5 font-mono text-[11px] text-muted">{color.hex}</p>
                </div>
              ))}
            </div>
            <div className="mt-6 flex flex-wrap gap-x-6 gap-y-2 border-t border-border pt-4 text-xs text-muted">
              <span>4px spacing base</span><span>8px control radius</span><span>12px card radius</span><span>160ms transitions</span>
            </div>
          </section>

          <section id="typography" className="scroll-mt-24 border-b border-border py-9 sm:py-10">
            <SectionTitle title="Typography" description="Inter Variable with compact headings, readable body text, and quiet metadata." />
            <div className="grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div><p className="mb-1 text-xs text-muted">Page heading · 32 / 600</p><p className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[32px]">Career overview</p></div>
                <div><p className="mb-1 text-xs text-muted">Section heading · 22 / 600</p><p className="text-[22px] font-semibold leading-7 tracking-tight">Your strengths</p></div>
                <div><p className="mb-1 text-xs text-muted">Body · 15 / 400</p><p className="text-[15px] leading-6 text-secondary">Review relevant skills and decide which opportunities to explore next.</p></div>
              </div>
              <div className="space-y-4 border-t border-border pt-4 md:border-l md:border-t-0 md:pl-6 md:pt-0">
                <div><p className="mb-1 text-xs text-muted">Control · 14 / 500</p><p className="text-sm font-medium">Update profile details</p></div>
                <div><p className="mb-1 text-xs text-muted">Metadata · 12 / 400</p><p className="text-xs text-muted">Last updated just now · Sample content</p></div>
                <p className="max-w-lg text-sm leading-6 text-secondary">Use medium weights for hierarchy. Reserve semibold for headings and short labels.</p>
              </div>
            </div>
          </section>

          <section id="components" className="scroll-mt-24 border-b border-border py-9 sm:py-10">
            <SectionTitle title="Buttons" description="Compact controls with clear intent and quiet interaction states." />
            <div className="flex flex-wrap items-center gap-2.5">
              <Button>Primary action</Button>
              <Button variant="secondary">Secondary</Button>
              <Button variant="outline">Outline</Button>
              <Button variant="ghost">Ghost</Button>
              <Button variant="danger">Remove item</Button>
              <Button icon={<Check aria-hidden="true" className="size-4" />}>With icon</Button>
              <Button loading>Working</Button>
              <Button disabled>Disabled</Button>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-2.5">
              <Button size="small">Small</Button><Button size="medium">Medium</Button><Button size="large">Large</Button>
              <span className="ml-1 text-xs text-muted">All use a consistent 8px radius and visible keyboard focus.</span>
            </div>

            <div className="mt-9 grid gap-8 lg:grid-cols-2">
              <div>
                <SectionTitle title="Form controls" description="Labels, helper text, validation, and character count." />
                <div className="space-y-4">
                  <Input label="Email address" type="email" placeholder="you@example.com" value={email} onChange={(event) => setEmail(event.target.value)} helperText="For this preview, the value stays in your browser." />
                  <Input label="Validation state" value="" readOnly error="Enter a valid email address." />
                  <Textarea label="Career note" placeholder="Add a short note…" value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={160} showCharacterCount helperText="This example does not submit or save your text." />
                  <div className="flex justify-end"><Button variant="ghost" size="small" onClick={() => { setEmail(''); setNotes('') }}>Clear fields</Button></div>
                </div>
              </div>
              <div>
                <SectionTitle title="Badges and feedback" description="Muted labels and compact semantic messages." />
                <div className="flex flex-wrap gap-2">
                  <Badge>Default</Badge><Badge variant="neutral">Neutral</Badge><Badge variant="success">Matched</Badge><Badge variant="warning">Review</Badge><Badge variant="danger">Unavailable</Badge>
                </div>
                <div className="mt-4 space-y-2">
                  {showSuccess && <Alert variant="success" title="Changes saved" onDismiss={() => setShowSuccess(false)}>Your example settings were saved locally.</Alert>}
                  {showInfo && <Alert variant="information" title="Illustrative content" onDismiss={() => setShowInfo(false)}>This preview does not contain real candidate analysis.</Alert>}
                  <Alert variant="warning" title="Review before sharing">Check details before sharing a resume.</Alert>
                  <Alert variant="error" title="Unable to load this example">Please try the preview action again.</Alert>
                </div>
              </div>
            </div>

            <div className="mt-9">
              <SectionTitle title="Progress indicators" description="Thin tracks with an accessible label and a restrained fill." />
              <div className="grid gap-5 sm:grid-cols-2">
                <ProgressBar label="Required skill coverage · sample" value={76} showPercentage color="success" />
                <ProgressBar label="Profile completeness · sample" value={58} showPercentage />
              </div>
              <div className="mt-5 flex items-center gap-3 text-sm text-secondary"><Spinner size="small" label="Loading preview" /> Loading state example</div>
            </div>
          </section>

          <section id="product-preview" className="scroll-mt-24 py-9 sm:py-10">
            <SectionTitle title="Product preview" description="Sample job match analysis · all values below are illustrative, not a real result." />
            <Card className="overflow-hidden">
              <CardHeader className="border-b border-border sm:flex-row sm:items-start sm:justify-between sm:gap-6">
                <div className="flex items-start gap-3">
                  <FileText aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-muted" strokeWidth={1.7} />
                  <div>
                    <CardTitle className="text-lg">Python Backend Developer</CardTitle>
                    <CardDescription className="mt-1">Sample job match · CareerLens AI preview</CardDescription>
                  </div>
                </div>
                <Badge variant="neutral" className="mt-3 w-fit sm:mt-0">Illustrative sample</Badge>
              </CardHeader>
              <CardContent className="grid gap-8 pt-5 lg:grid-cols-[0.75fr_1.25fr]">
                <div className="flex items-center gap-5 lg:block">
                  <div className="min-w-24">
                    <p className="text-xs font-medium text-muted">Match score</p>
                    <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">76<span className="text-lg font-normal text-muted">%</span></p>
                  </div>
                  <div className="flex-1 lg:mt-5">
                    <ProgressBar label="Required skill coverage" value={76} showPercentage color="success" />
                    <p className="mt-2 text-xs leading-5 text-muted">Example coverage indicator for this sample role.</p>
                  </div>
                </div>
                <div className="grid gap-6 border-t border-border pt-5 sm:grid-cols-2 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0">
                  <div>
                    <p className="text-xs font-medium text-muted">Matched skills</p>
                    <div className="mt-2 flex flex-wrap gap-2"><Badge variant="success">Python</Badge><Badge variant="success">FastAPI</Badge><Badge variant="success">Git</Badge></div>
                  </div>
                  <div>
                    <p className="text-xs font-medium text-muted">Skills to explore</p>
                    <div className="mt-2 flex flex-wrap gap-2"><Badge variant="neutral">PostgreSQL</Badge><Badge variant="neutral">Docker</Badge></div>
                  </div>
                  <div className="sm:col-span-2">
                    <p className="text-xs font-medium text-muted">One actionable recommendation</p>
                    <p className="mt-1 text-sm leading-6 text-secondary">Build a small API endpoint backed by PostgreSQL, then document how it handles errors and validates input.</p>
                  </div>
                </div>
              </CardContent>
              <CardFooter className="flex-wrap justify-between gap-3 bg-subtle/60">
                <p className="text-xs text-muted">Sample data only · No resume or job description was analyzed.</p>
                <Button variant="ghost" size="small" onClick={runInteraction} loading={isLoading} trailingIcon={<ArrowRight aria-hidden="true" className="size-3.5" />}>{isLoading ? 'Preparing' : 'Preview interaction'}</Button>
              </CardFooter>
            </Card>
            {interactionComplete && <p className="mt-3 text-sm text-accent" role="status">Preview interaction completed locally.</p>}
          </section>
        </Container>
      </main>
    </div>
  )
}

export default DesignSystemPage
