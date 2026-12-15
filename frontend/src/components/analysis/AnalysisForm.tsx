import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Button, Alert } from '../ui'
import { createAnalysisPayload, validateAnalysisForm, validateResumeFiles } from '../../lib/analysisValidation'
import type { AnalysisFormErrors, AnalysisSubmissionPayload } from '../../types/analysis'
import { JobDetailsForm } from './JobDetailsForm'
import { ResumeDropzone } from './ResumeDropzone'

interface AnalysisFormProps {
  onSubmitReady?: (payload: AnalysisSubmissionPayload) => void
}

export function AnalysisForm({ onSubmitReady }: AnalysisFormProps) {
  const [file, setFile] = useState<File | null>(null)
  const [jobTitle, setJobTitle] = useState('')
  const [jobDescription, setJobDescription] = useState('')
  const [errors, setErrors] = useState<AnalysisFormErrors>({})
  const [confirmation, setConfirmation] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const confirmationTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => () => {
    if (confirmationTimer.current) clearTimeout(confirmationTimer.current)
  }, [])

  function clearFeedback() {
    setConfirmation(false)
    if (confirmationTimer.current) {
      clearTimeout(confirmationTimer.current)
      confirmationTimer.current = null
    }
  }

  function handleFilesSelected(files: File[]) {
    const result = validateResumeFiles(files)
    if (!result.valid) {
      setErrors((current) => ({ ...current, file: result.error }))
      clearFeedback()
      return
    }
    setFile(result.file)
    setErrors((current) => ({ ...current, file: undefined }))
    clearFeedback()
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors = validateAnalysisForm(file, jobTitle, jobDescription)
    setErrors(nextErrors)
    clearFeedback()

    const firstInvalid = nextErrors.file ? 'resume-file-input'
      : nextErrors.job_title ? 'job-title'
        : nextErrors.job_description ? 'job-description' : null

    if (firstInvalid) {
      document.getElementById(firstInvalid)?.focus()
      return
    }

    if (!file) return
    const payload = createAnalysisPayload(file, jobTitle, jobDescription)
    onSubmitReady?.(payload)
    setConfirmation(true)
    confirmationTimer.current = setTimeout(() => setConfirmation(false), 6000)
  }

  function handleClear() {
    setFile(null)
    setJobTitle('')
    setJobDescription('')
    setErrors({})
    clearFeedback()
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="grid gap-8" aria-label="Resume analysis form">
      <section aria-labelledby="upload-resume-heading" className="grid gap-4">
        <div>
          <h2 id="upload-resume-heading" className="text-base font-semibold text-heading">Upload resume</h2>
          <p className="mt-1 text-sm text-secondary">Choose the resume you would like to use for this comparison.</p>
        </div>
        <ResumeDropzone file={file} error={errors.file} inputRef={inputRef} onFilesSelected={handleFilesSelected} onRemove={() => {
          setFile(null)
          setErrors((current) => ({ ...current, file: undefined }))
          clearFeedback()
          if (inputRef.current) inputRef.current.value = ''
        }} />
      </section>

      <JobDetailsForm
        jobTitle={jobTitle}
        jobDescription={jobDescription}
        errors={errors}
        onJobTitleChange={(value) => {
          setJobTitle(value)
          setErrors((current) => ({ ...current, job_title: undefined }))
          clearFeedback()
        }}
        onJobDescriptionChange={(value) => {
          setJobDescription(value)
          setErrors((current) => ({ ...current, job_description: undefined }))
          clearFeedback()
        }}
      />

      {confirmation && (
        <Alert variant="success" title="Ready for analysis">
          Your resume and job description are ready for analysis. No data has been sent.
        </Alert>
      )}

      <div className="flex flex-col-reverse gap-3 border-t border-border pt-5 sm:flex-row sm:justify-end">
        <Button variant="outline" onClick={handleClear}>Clear form</Button>
        <Button type="submit">Analyze match</Button>
      </div>
    </form>
  )
}
