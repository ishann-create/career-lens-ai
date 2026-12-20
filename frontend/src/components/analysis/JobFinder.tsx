import { useState } from 'react'
import axios from 'axios'
import { apiClient } from '../../api/client'
import { getAuthenticationCsrfToken } from '../../api/auth'
import { MAX_JOB_DESCRIPTION_LENGTH, MAX_JOB_TITLE_LENGTH } from '../../constants/analysis'

type Job = {
  title: string
  company: string
  location: string
  url: string
  description: string
  shared: string[]
}
type Results = { items: Job[]; skills_found: boolean; unavailable: string[] }

export function JobFinder({ file, disabled, select }: {
  file: File
  disabled: boolean
  select: (title: string, description: string) => void
}) {
  const [location, setLocation] = useState('')
  const [results, setResults] = useState<Results | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function search() {
    if (busy || disabled) return
    setBusy(true)
    setError('')
    setResults(null)
    try {
      const body = new FormData()
      body.append('file', file)
      body.append('location', location.trim())
      await getAuthenticationCsrfToken()
      const response = await apiClient.post<Results>('api/v1/matches/jobs', body)
      setResults(response.data)
    } catch (cause) {
      const code = axios.isAxiosError(cause) ? cause.response?.status : undefined
      setError(code === 429 ? 'Too many searches. Wait a minute and try again.'
        : code === 400 || code === 422 ? 'Unable to read the resume. Try a text-based PDF or DOCX.'
        : 'Could not search job boards. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-label="Find jobs" className="grid gap-3 rounded-panel border border-border p-4">
      <h2 className="text-lg font-semibold text-heading">Find jobs with this resume</h2>
      <p className="text-sm text-secondary">Search Canonical, Grafana Labs and GitLab by shared skills. Your resume stays with CareerLens. Check eligibility on the employer’s site.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="grid flex-1 gap-1 text-sm text-heading">Location contains (optional)
          <input className="min-h-11 rounded-control border border-border px-3" value={location}
            maxLength={100} disabled={busy || disabled} placeholder="India or Remote"
            onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); void search() } }}
            onChange={e => { setLocation(e.target.value); setResults(null) }} />
        </label>
        <button className="min-h-11 rounded-control bg-heading px-5 text-sm font-medium text-white disabled:opacity-60"
          type="button" disabled={busy || disabled} onClick={() => void search()}>
          {busy ? 'Searching…' : 'Find jobs'}
        </button>
      </div>
      <div role="status" className="text-sm text-secondary">
        {error}
        {results && (!results.skills_found ? 'No recognized resume skills. Check that the file contains selectable text.'
          : results.items.length ? 'Top results by shared skill count. Use a listing to replace the job details below.'
          : 'No overlapping skills found here. Try clearing the location or paste a listing below.')}
        {results?.unavailable.length ? <p>Unavailable boards — {results.unavailable.join(', ')}</p> : null}
      </div>
      {results?.items.map(job => (
        <article key={job.url} className="grid gap-2 border-t border-border pt-3 text-sm">
          <h3 className="font-semibold text-heading">{job.title}</h3>
          <p>{job.company} · {job.location}</p>
          <p className="text-secondary">Shared skills · {job.shared.join(', ')}</p>
          <div className="flex flex-wrap gap-4 font-medium text-accent">
            <a href={job.url} target="_blank" rel="noopener noreferrer" className="underline">View &amp; apply ↗</a>
            {job.description.length <= MAX_JOB_DESCRIPTION_LENGTH && job.title.length <= MAX_JOB_TITLE_LENGTH
              ? <button type="button" disabled={disabled} onClick={() => select(job.title, job.description)}>Use this listing ↓</button>
              : <span>Long listing · paste relevant sections below</span>}
          </div>
        </article>
      ))}
    </section>
  )
}
