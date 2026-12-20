import type { MatchAnalysisResponse } from './match'

export interface RecommendationHealth {
  provider?: 'ollama' | 'groq' | 'rule_based'
  available: boolean
  configured_model: string
  model_available: boolean
  ready: boolean
}

export interface ResumeImprovement {
  suggestion: string
  rationale: string
}

export interface LearningRoadmapItem {
  skill: string
  priority: 'high' | 'medium'
  requirement_type: 'required' | 'preferred'
  reason: string
  suggested_foundations: string[]
  action: string
}

export interface ProjectIdea {
  title: string
  description: string
  skills: string[]
}

export interface CareerRecommendations {
  available: boolean
  source: 'ollama' | 'groq' | 'rule_based_fallback'
  model: string
  career_assessment: string
  resume_improvements: ResumeImprovement[]
  learning_roadmap: LearningRoadmapItem[]
  project_ideas: ProjectIdea[]
  generation_time_seconds: number | null
  validation_status: string
}

export interface RecommendationAnalysisResponse {
  match_report: MatchAnalysisResponse
  recommendations: CareerRecommendations
  warnings: string[]
}

export type RecommendationGenerationStatus =
  | 'idle'
  | 'checking'
  | 'generating'
  | 'success'
  | 'fallback'
  | 'partial'
  | 'error'
  | 'cancelled'
