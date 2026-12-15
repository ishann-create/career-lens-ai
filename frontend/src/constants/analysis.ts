export const MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024
export const MAX_RESUME_SIZE_LABEL = '5 MB'
export const MAX_JOB_TITLE_LENGTH = 200
export const MIN_JOB_DESCRIPTION_LENGTH = 20
export const MAX_JOB_DESCRIPTION_LENGTH = 20_000

export const ACCEPTED_RESUME_EXTENSIONS = ['pdf', 'docx'] as const
export const ACCEPTED_RESUME_MIME_TYPES = [
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
] as const

export const RESUME_FILE_INPUT_ACCEPT = [
  '.pdf',
  '.docx',
  ...ACCEPTED_RESUME_MIME_TYPES,
].join(',')
