import type { AnalysisSubmissionPayload } from './analysis'

export type InterviewDifficulty = 'beginner' | 'intermediate' | 'advanced'
export type InterviewQuestionCategory = 'technical' | 'practical' | 'skill_gap' | 'scenario_based' | 'behavioral' | (string & {})
export type InterviewSkillStatus = 'matched' | 'missing_required' | 'missing_preferred' | 'unclassified' | 'general' | (string & {})

export interface InterviewGenerationRequest {
  analysis: AnalysisSubmissionPayload
  difficulty: InterviewDifficulty
  question_count: number
  include_answers: boolean
  external_ai_consent?: boolean
}

export interface InterviewQuestion {
  id: number
  category: InterviewQuestionCategory
  skill: string | null
  difficulty: InterviewDifficulty
  question: string
  hint: string
  sample_answer: string | null
  skill_status: InterviewSkillStatus
}

export interface InterviewDiagnostics {
  server_available: boolean | null
  model_available: boolean | null
  generation_attempt_count: number
  completion_reason: string | null
  input_token_count: number | null
  output_token_count: number | null
  generation_duration_seconds: number | null
  json_parsing_status: 'not_started' | 'passed' | 'failed'
  schema_validation_status: 'not_started' | 'passed' | 'failed'
  question_validation_status: 'not_started' | 'passed' | 'failed'
  sample_answer_validation_status: 'not_requested' | 'not_started' | 'passed' | 'partial'
  fallback_reason: string | null
  exception_class: string | null
}

export interface InterviewResponse {
  job_title: string | null
  difficulty: InterviewDifficulty
  requested_questions: number
  total_questions: number
  available: boolean
  source: 'ollama' | 'groq' | 'rule_based_fallback'
  model: string
  questions: InterviewQuestion[]
  generation_time_seconds: number | null
  warnings: string[]
  diagnostics: InterviewDiagnostics
}

export type InterviewStatus = 'configuration' | 'generating' | 'practicing' | 'summary' | 'error' | 'cancelled'
export type InterviewView = 'practice' | 'summary'
