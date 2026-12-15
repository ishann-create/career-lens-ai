import {
  ACCEPTED_RESUME_EXTENSIONS,
  ACCEPTED_RESUME_MIME_TYPES,
  MAX_JOB_DESCRIPTION_LENGTH,
  MAX_JOB_TITLE_LENGTH,
  MAX_RESUME_SIZE_BYTES,
  MIN_JOB_DESCRIPTION_LENGTH,
} from '../constants/analysis'
import type { AnalysisFormErrors, AnalysisSubmissionPayload, ResumeFileValidationResult } from '../types/analysis'

/** Validate one selected resume against the limits also enforced by the backend. */
export function validateResumeFile(file: File): string | undefined {
  if (file.size === 0) return 'This file is empty. Choose a non-empty PDF or DOCX file.'

  const extension = file.name.split('.').pop()?.toLowerCase()
  if (!extension || !ACCEPTED_RESUME_EXTENSIONS.includes(extension as typeof ACCEPTED_RESUME_EXTENSIONS[number])) {
    return 'Choose a PDF or DOCX file. Legacy DOC files are not supported.'
  }

  if (file.size > MAX_RESUME_SIZE_BYTES) return 'The file must be 5 MB or smaller.'

  const mimeType = file.type.trim().toLowerCase()
  if (mimeType && !ACCEPTED_RESUME_MIME_TYPES.includes(mimeType as typeof ACCEPTED_RESUME_MIME_TYPES[number])) {
    return 'The selected file reports an unsupported file type. Choose a PDF or DOCX file.'
  }

  return undefined
}

/** Reject empty and multiple selections, including multiple files dropped together. */
export function validateResumeFiles(files: readonly File[]): ResumeFileValidationResult {
  if (files.length === 0) return { valid: false, error: 'Choose a resume file to continue.' }
  if (files.length > 1) return { valid: false, error: 'Choose one resume file at a time.' }

  const [file] = files
  const error = validateResumeFile(file)
  return error ? { valid: false, error } : { valid: true, file }
}

export function validateJobTitle(value: string): string | undefined {
  return value.length > MAX_JOB_TITLE_LENGTH
    ? `Job title must be ${MAX_JOB_TITLE_LENGTH} characters or fewer.`
    : undefined
}

export function validateJobDescription(value: string): string | undefined {
  if (!value.trim()) return 'Enter a job description.'
  if (value.trim().length < MIN_JOB_DESCRIPTION_LENGTH) {
    return `Enter at least ${MIN_JOB_DESCRIPTION_LENGTH} non-whitespace characters.`
  }
  if (value.length > MAX_JOB_DESCRIPTION_LENGTH) {
    return `Job description must be ${MAX_JOB_DESCRIPTION_LENGTH.toLocaleString()} characters or fewer.`
  }
  return undefined
}

export function validateAnalysisForm(
  file: File | null,
  jobTitle: string,
  jobDescription: string,
): AnalysisFormErrors {
  const errors: AnalysisFormErrors = {}

  if (!file) errors.file = 'Choose a resume file to continue.'
  else errors.file = validateResumeFile(file)

  errors.job_title = validateJobTitle(jobTitle)
  errors.job_description = validateJobDescription(jobDescription)
  return errors
}

/** Build the future multipart submission values only after the form is valid. */
export function createAnalysisPayload(
  file: File,
  jobTitle: string,
  jobDescription: string,
): AnalysisSubmissionPayload {
  const trimmedTitle = jobTitle.trim()
  return {
    file,
    job_description: jobDescription.trim(),
    ...(trimmedTitle ? { job_title: trimmedTitle } : {}),
  }
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function getResumeTypeLabel(file: File): string {
  const extension = file.name.split('.').pop()?.toLowerCase()
  return extension === 'pdf' ? 'PDF document' : 'DOCX document'
}
