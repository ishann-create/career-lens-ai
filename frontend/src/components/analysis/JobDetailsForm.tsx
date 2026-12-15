import { MAX_JOB_DESCRIPTION_LENGTH, MAX_JOB_TITLE_LENGTH, MIN_JOB_DESCRIPTION_LENGTH } from '../../constants/analysis'
import { Input, Textarea } from '../ui'

interface JobDetailsFormProps {
  jobTitle: string
  jobDescription: string
  errors: { job_title?: string; job_description?: string }
  onJobTitleChange: (value: string) => void
  onJobDescriptionChange: (value: string) => void
  disabled?: boolean
}

export function JobDetailsForm({ jobTitle, jobDescription, errors, onJobTitleChange, onJobDescriptionChange, disabled = false }: JobDetailsFormProps) {
  return (
    <section aria-labelledby="job-details-heading" className="grid gap-5">
      <div>
        <h2 id="job-details-heading" className="text-base font-semibold text-heading">Job details</h2>
        <p className="mt-1 text-sm text-secondary">Add the role information you want to compare with your resume.</p>
      </div>
      <Input
        id="job-title"
        label={<span className="flex items-center gap-2">Job title <span className="text-xs font-normal text-muted">Optional</span></span>}
        placeholder="e.g. Python Backend Developer"
        value={jobTitle}
        disabled={disabled}
        maxLength={MAX_JOB_TITLE_LENGTH}
        error={errors.job_title}
        onChange={(event) => onJobTitleChange(event.currentTarget.value)}
      />
      <Textarea
        id="job-description"
        label="Job description"
        placeholder="Paste the job description, including responsibilities, required skills and qualifications."
        value={jobDescription}
        disabled={disabled}
        error={errors.job_description}
        helperText={`Enter ${MIN_JOB_DESCRIPTION_LENGTH}–${MAX_JOB_DESCRIPTION_LENGTH.toLocaleString()} characters. The count includes spaces.`}
        showCharacterCount
        onChange={(event) => onJobDescriptionChange(event.currentTarget.value)}
      />
    </section>
  )
}
