import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Badge, Button, Card, CardContent, CardHeader, ProgressBar, Spinner } from '../components/ui'
import { changePersistentInterviewStatus, fetchPersistentInterview, SavedGuidanceError, updatePersistentAnswer } from '../api/savedGuidance'
import type { PersistentInterviewSession } from '../api/savedGuidance'

type SaveState = 'saved' | 'saving' | 'error'

export default function PersistentInterviewPage() {
  const { sessionId = '' } = useParams<{ sessionId: string }>()
  const [session, setSession] = useState<PersistentInterviewSession | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saveState, setSaveState] = useState<SaveState>('saved')
  const [position, setPosition] = useState(1)
  const [reviewing, setReviewing] = useState(false)
  const [openHints, setOpenHints] = useState<string[]>([])
  const [openSampleAnswers, setOpenSampleAnswers] = useState<string[]>([])
  const [retry, setRetry] = useState(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pendingSave = useRef<Promise<boolean>>(Promise.resolve(true))
  const pendingDraft = useRef<{ questionId: string; text: string } | null>(null)
  const failedChange = useRef<{ questionId: string; change: Parameters<typeof updatePersistentAnswer>[2] } | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    void fetchPersistentInterview(sessionId, controller.signal).then((loaded) => {
      if (controller.signal.aborted) return
      setSession(loaded)
      setPosition(Math.min(loaded.current_position, Math.max(loaded.questions.length, 1)))
      setOpenHints(loaded.questions.filter((question) => question.answer.hint_viewed).map((question) => question.id))
      setOpenSampleAnswers(loaded.questions.filter((question) => question.answer.sample_answer_viewed).map((question) => question.id))
      setError(null)
    }).catch((loadError: unknown) => {
      if (!controller.signal.aborted) setError(loadError instanceof SavedGuidanceError ? loadError.message : 'Interview session could not be loaded.')
    })
    return () => { controller.abort(); if (timer.current) clearTimeout(timer.current) }
  }, [sessionId, retry])

  const persist = useCallback((questionId: string, change: Parameters<typeof updatePersistentAnswer>[2]) => {
    setSaveState('saving')
    pendingSave.current = pendingSave.current.then(async () => {
      try {
        const updated = await updatePersistentAnswer(sessionId, questionId, change)
        setSession(updated)
        failedChange.current = null
        setSaveState('saved')
        return true
      } catch (saveError) {
        failedChange.current = { questionId, change }
        setSaveState('error')
        setError(saveError instanceof SavedGuidanceError ? saveError.message : 'Your answer could not be saved.')
        return false
      }
    })
    return pendingSave.current
  }, [sessionId])

  const flushPending = useCallback(() => {
    if (timer.current) clearTimeout(timer.current)
    timer.current = null
    const draft = pendingDraft.current
    pendingDraft.current = null
    return draft ? persist(draft.questionId, { answer_text: draft.text }) : pendingSave.current
  }, [persist])

  const retryFailedSave = useCallback(() => {
    const failed = failedChange.current
    if (failed) void persist(failed.questionId, failed.change)
  }, [persist])

  const current = session?.questions.find((question) => question.position === position)
  const practicedCount = session?.questions.filter((question) => question.answer.is_practiced).length ?? 0
  const allDone = Boolean(session && session.questions.length > 0 && practicedCount === session.questions.length)
  const isSummary = (session?.status === 'completed' || allDone) && !reviewing

  async function goTo(next: number) {
    if (!await flushPending()) return
    setPosition(Math.max(1, Math.min(session?.questions.length ?? 1, next)))
  }

  async function resume() {
    try {
      const updated = await changePersistentInterviewStatus(sessionId, 'resume')
      setSession(updated)
      setPosition(updated.current_position)
      setReviewing(false)
      setError(null)
    } catch (resumeError) {
      setError(resumeError instanceof SavedGuidanceError ? resumeError.message : 'Practice could not be resumed.')
    }
  }

  async function reviewQuestions() {
    if (!await flushPending()) return
    try {
      const updated = await changePersistentInterviewStatus(sessionId, 'resume')
      setSession(updated)
      setPosition(1)
      setReviewing(true)
      setError(null)
    } catch (reviewError) {
      setError(reviewError instanceof SavedGuidanceError ? reviewError.message : 'Questions could not be reopened.')
    }
  }

  async function complete() {
    if (!await flushPending()) return
    try { setSession(await changePersistentInterviewStatus(sessionId, 'complete')); setReviewing(false); setError(null) }
    catch (completeError) { setError(completeError instanceof SavedGuidanceError ? completeError.message : 'The summary could not be saved.') }
  }

  if (!session && !error) return <div role="status" className="grid min-h-64 place-items-center"><Spinner label="Loading saved interview" /></div>
  if (!session) return <section className="mx-auto grid max-w-xl gap-4"><h1 className="text-2xl font-semibold text-heading">Interview unavailable</h1><Alert variant="error" title="Could not load this session">{error}</Alert><div className="flex gap-2"><Button variant="outline" onClick={() => setRetry((value) => value + 1)}>Try again</Button><Link to="/history" className="inline-flex min-h-10 items-center rounded-control border border-border px-3.5 text-sm font-medium text-heading">Saved reports</Link></div></section>

  return <section className="grid min-w-0 gap-5" aria-labelledby="persistent-interview-heading">
    <header className="flex flex-wrap items-end justify-between gap-3"><div><Link to={`/history/${session.analysis_id}`} className="text-sm text-secondary hover:text-heading">← Back to saved analysis</Link><h1 id="persistent-interview-heading" className="mt-3 text-2xl font-semibold tracking-tight text-heading">Interview practice</h1><p className="mt-1 text-sm text-secondary">Your questions and written answers are saved to this session.</p></div><Badge variant={session.source !== 'rule_based_fallback' ? 'success' : 'warning'}>{session.source === 'groq' ? 'Groq AI' : session.source === 'ollama' ? 'Ollama AI' : 'Rule-based fallback'}</Badge></header>
    {error && <Alert variant="error" title="Practice update needs attention">{error}</Alert>}
    {isSummary ? <>
      <Card><CardHeader><h2 className="text-lg font-semibold text-heading">Practice summary</h2><p className="text-sm text-secondary">{practicedCount} of {session.questions.length} questions marked practiced.</p></CardHeader><CardContent className="grid gap-4"><ProgressBar value={session.questions.length ? practicedCount / session.questions.length * 100 : 0} label="Interview practice progress" showPercentage color="success"/><ol className="grid gap-3">{session.questions.map((question) => <li key={question.id} className="rounded-control border border-border p-3"><p className="text-sm font-medium text-heading">{question.position}. {question.question}</p><p className="mt-2 whitespace-pre-wrap text-sm text-secondary">{question.answer.answer_text || 'No written answer saved.'}</p></li>)}</ol><div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => void reviewQuestions()}>Review questions</Button>{!allDone && <Button onClick={() => void resume()}>Continue practicing</Button>}</div></CardContent></Card>
    </> : current ? <>
      <div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><Badge variant="neutral">{session.difficulty}</Badge><span className="text-xs text-secondary">Question {position} of {session.questions.length}</span></div><div className="flex items-center gap-2"><span role="status" className="text-xs text-secondary">{saveState === 'saving' ? 'Saving…' : saveState === 'error' ? 'Save failed' : 'Saved'}</span>{saveState === 'error' && <Button size="small" variant="outline" onClick={retryFailedSave}>Retry save</Button>}</div></div>
      <ProgressBar value={session.questions.length ? practicedCount / session.questions.length * 100 : 0} label={`${practicedCount} of ${session.questions.length} practiced`} showPercentage color="success"/>
      <Card><CardHeader><p className="text-xs uppercase tracking-wide text-secondary">{current.category.replaceAll('_', ' ')}{current.skill ? ` · ${current.skill}` : ''}</p><h2 className="mt-2 text-xl font-semibold leading-8 text-heading">{current.question}</h2></CardHeader><CardContent className="grid gap-4">
        {session.include_answers && current.sample_answer?.trim() && <details open={openSampleAnswers.includes(current.id)} onToggle={(event) => { const opened = (event.currentTarget as HTMLDetailsElement).open; setOpenSampleAnswers((values) => opened ? [...new Set([...values, current.id])] : values.filter((id) => id !== current.id)); if (opened && !current.answer.sample_answer_viewed) void flushPending().then((saved) => saved && persist(current.id, { sample_answer_viewed: true })) }}><summary className="cursor-pointer rounded-control border border-border bg-subtle p-3 text-sm font-medium text-heading">Show sample answer</summary><p className="mt-2 text-sm text-secondary">{current.sample_answer}</p></details>}
        {(!session.include_answers || !current.sample_answer?.trim()) && (
          <p className="text-sm text-secondary">{session.include_answers
            ? 'No sample answer is available for this question.'
            : 'Start another interview with sample answers enabled to see examples.'}</p>
        )}
        <label className="grid gap-2 text-sm font-medium text-heading" htmlFor="saved-interview-answer">Your answer<textarea id="saved-interview-answer" maxLength={10000} rows={6} className="rounded-control border border-border p-3 font-normal focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent" value={current.answer.answer_text ?? ''} onChange={(event) => { const text = event.currentTarget.value; setSession((value) => value && ({ ...value, questions: value.questions.map((q) => q.id === current.id ? { ...q, answer: { ...q.answer, answer_text: text } } : q) })); pendingDraft.current = { questionId: current.id, text }; if (timer.current) clearTimeout(timer.current); timer.current = setTimeout(() => { void flushPending() }, 500) }} onBlur={() => { void flushPending() }}/></label>
        {current.hint && <details open={openHints.includes(current.id)} onToggle={(event) => { const opened = (event.currentTarget as HTMLDetailsElement).open; setOpenHints((values) => opened ? [...new Set([...values, current.id])] : values.filter((id) => id !== current.id)); if (opened && !current.answer.hint_viewed) void flushPending().then((saved) => saved && persist(current.id, { hint_viewed: true })) }}><summary className="cursor-pointer text-sm font-medium text-heading">Show hint</summary><p className="mt-2 text-sm text-secondary">{current.hint}</p></details>}
        <label className="flex items-center gap-2 text-sm text-heading"><input type="checkbox" checked={current.answer.is_practiced} onChange={(event) => { const practiced = event.currentTarget.checked; void flushPending().then((saved) => saved && persist(current.id, { is_practiced: practiced })) }}/>Mark this question practiced</label>
        <div className="flex flex-wrap justify-between gap-2 border-t border-border pt-4"><Button variant="outline" disabled={position <= 1} onClick={() => void goTo(position - 1)}>Previous</Button><div className="flex gap-2"><Button variant="outline" onClick={() => void complete()}>View summary</Button><Button onClick={() => position < session.questions.length ? void goTo(position + 1) : void complete()}>{position < session.questions.length ? 'Next question' : 'Finish practice'}</Button></div></div>
      </CardContent></Card>
    </> : <Alert variant="warning" title="No questions are available">This saved interview does not contain any questions.</Alert>}
    <p className="text-xs leading-5 text-secondary">Generated guidance and answers are retained with your saved account data until you delete this interview session or its parent analysis.</p>
  </section>
}
