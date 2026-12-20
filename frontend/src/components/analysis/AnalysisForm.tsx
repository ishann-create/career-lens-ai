import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Button, Spinner } from '../ui'
import { createAnalysisPayload, validateAnalysisForm, validateResumeFiles } from '../../lib/analysisValidation'
import type { AnalysisFormErrors } from '../../types/analysis'
import { useAnalysis } from '../../context/useAnalysis'
import { JobFinder } from './JobFinder'
import { JobDetailsForm } from './JobDetailsForm'
import { ResumeDropzone } from './ResumeDropzone'

export function AnalysisForm() {
  const navigate = useNavigate()
  const { status, error, fieldErrors, retryable, analyze, cancelAnalysis, clearAnalysis, clearRequestError } = useAnalysis()
  const isLoading = status === 'loading'
  const [file, setFile] = useState<File | null>(null)
  const [jobTitle, setJobTitle] = useState('')
  const [jobDescription, setJobDescription] = useState('')
  const [jobAiConsent, setJobAiConsent] = useState(false)
  const [saveAnalysis, setSaveAnalysis] = useState(false)
  const [errors, setErrors] = useState<AnalysisFormErrors>({})
  const inputRef = useRef<HTMLInputElement>(null)
  const submitInFlight = useRef(false)

  useEffect(() => () => cancelAnalysis(), [cancelAnalysis])

  function handleFilesSelected(files: File[]) {
    clearRequestError()
    const result = validateResumeFiles(files)
    if (!result.valid) {
      setErrors((current) => ({ ...current, file: result.error }))
      return
    }
    setFile(result.file)
    setErrors((current) => ({ ...current, file: undefined }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isLoading || submitInFlight.current) return
    const nextErrors = validateAnalysisForm(file, jobTitle, jobDescription)
    setErrors(nextErrors)

    const firstInvalid = nextErrors.file ? 'resume-file-input'
      : nextErrors.job_title ? 'job-title'
        : nextErrors.job_description ? 'job-description' : null

    if (firstInvalid) {
      document.getElementById(firstInvalid)?.focus()
      return
    }

    if (!file) return
    const payload = { ...createAnalysisPayload(file, jobTitle, jobDescription), save_analysis: saveAnalysis, job_ai_consent: jobAiConsent }
    setJobAiConsent(false)
    submitInFlight.current = true
    try {
      const succeeded = await analyze(payload)
      if (succeeded) navigate('/results')
    } finally {
      submitInFlight.current = false
    }
  }

  function handleClear() {
    if (isLoading) return
    setFile(null)
    setJobTitle('')
    setJobAiConsent(false)
    setJobDescription('')
    setSaveAnalysis(false)
    setErrors({})
    clearAnalysis()
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} noValidate className="grid gap-8" aria-label="Resume analysis form" aria-busy={isLoading}>
      <section aria-labelledby="upload-resume-heading" className="grid gap-4">
        <div>
          <h2 id="upload-resume-heading" className="text-base font-semibold text-heading">Upload resume</h2>
          <p className="mt-1 text-sm text-secondary">Upload a resume to find openings or compare a job you already have.</p>
        </div>
        <ResumeDropzone file={file} error={errors.file ?? fieldErrors.file} inputRef={inputRef} disabled={isLoading} onFilesSelected={handleFilesSelected} onRemove={() => {
          clearRequestError()
          setFile(null)
          setErrors((current) => ({ ...current, file: undefined }))
          if (inputRef.current) inputRef.current.value = ''
        }} />
      </section>

      {file && <JobFinder key={file.name + file.lastModified + file.size} file={file} disabled={isLoading}
        select={(title, description) => {
          setJobTitle(title)
          setJobAiConsent(false)
          setJobDescription(description)
          clearRequestError()
          setErrors({})
          document.getElementById('job-description')?.focus()
        }} />}

      <JobDetailsForm
        jobTitle={jobTitle}
        jobDescription={jobDescription}
        errors={{ ...fieldErrors, ...errors }}
        disabled={isLoading}
        onJobTitleChange={(value) => {
          clearRequestError()
          setJobTitle(value)
          setErrors((current) => ({ ...current, job_title: undefined }))
        }}
        onJobDescriptionChange={(value) => {
          clearRequestError()
          setJobAiConsent(false)
          setJobDescription(value)
          setErrors((current) => ({ ...current, job_description: undefined }))
        }}
      />

      <label className="flex items-start gap-3 rounded-control border border-border p-4 text-sm">
        <input type="checkbox" className="mt-1 size-4 shrink-0 accent-emerald-800"
          checked={jobAiConsent} disabled={isLoading}
          onChange={(event) => setJobAiConsent(event.currentTarget.checked)} />
        <span>
          <strong>Use Groq AI for unclear skills in this analysis</strong>
          <span className="mt-1 block text-xs leading-5 text-secondary">
            Optional. Sends short job description excerpts and skill names to Groq.
            Your resume stays out of this request. Leave unchecked for local classification.
            Editing the description clears this choice.
          </span>
        </span>
      </label>

      <fieldset className="rounded-control border border-border bg-subtle/40 p-4">
        <legend className="px-1 text-sm font-semibold text-heading">Analysis history</legend>
        <label htmlFor="save-analysis" className="flex min-h-11 cursor-pointer items-start gap-3 py-1">
          <input
            id="save-analysis"
            type="checkbox"
            checked={saveAnalysis}
            onChange={(event) => setSaveAnalysis(event.currentTarget.checked)}
            disabled={isLoading}
            className="mt-1 size-4 shrink-0 accent-emerald-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          />
          <span className="text-sm font-medium text-heading">Save this analysis to my history</span>
        </label>
        <p className="ml-7 max-w-2xl text-xs leading-5 text-secondary">
          When selected, CareerLens saves resume file metadata and the validated analysis results so you can reopen this report. The uploaded file, extracted resume text, and job description are not retained.
        </p>
      </fieldset>

      {isLoading && (
        <div className="flex items-start gap-3 rounded-control border border-border bg-subtle/60 px-4 py-3" role="status" aria-live="polite">
          <Spinner label="Analyzing your resume" />
          <div>
            <p className="text-sm font-medium text-heading">Analyzing your resume…</p>
            <p className="mt-1 text-xs leading-5 text-secondary">The first analysis may take a little longer while the model loads.</p>
          </div>
        </div>
      )}

      {status === 'error' && error && (
        <div className="grid gap-3">
          <Alert variant="error" title="Analysis could not be completed">{error}</Alert>
          {retryable && <div><Button variant="outline" onClick={(event) => {
            const form = event.currentTarget.form
            form?.requestSubmit()
          }}>Try again</Button></div>}
        </div>
      )}

      <div className="flex flex-col-reverse gap-3 border-t border-border pt-5 sm:flex-row sm:justify-end">
        <Button disabled={isLoading} variant="outline" onClick={handleClear}>Clear form</Button>
        {isLoading ? (
          <Button variant="outline" onClick={cancelAnalysis}>Cancel analysis</Button>
        ) : (
          <Button type="submit">Analyze match</Button>
        )}
      </div>
    </form>
  )
}
