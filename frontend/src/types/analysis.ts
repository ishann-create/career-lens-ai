export interface AnalysisSubmissionPayload {
  file: File
  job_description: string
  job_title?: string
  save_analysis?: boolean
  job_ai_consent?: boolean
}

export interface AnalysisFormErrors {
  file?: string
  job_title?: string
  job_description?: string
}

export type ResumeFileValidationResult =
  | { valid: true; file: File }
  | { valid: false; error: string }
