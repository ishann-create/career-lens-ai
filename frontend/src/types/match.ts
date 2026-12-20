export interface ExperienceMatch {
  required_min_years: number | null
  required_max_years: number | null
  evaluated: boolean
}

export interface EmbeddingMetadata {
  model_name: string
  dimension: number | null
  resume_chunks: number | null
  job_chunks: number | null
  available: boolean
}

export interface SkillGapSummary {
  total_required_skills: number
  matched_required_count: number
  missing_required_count: number
  total_preferred_skills: number
  matched_preferred_count: number
  missing_preferred_count: number
  unclassified_gap_count: number
  total_unique_missing_skills: number
  relevant_strengths_count: number
  additional_skills_count: number
}

export interface SkillGapItem {
  skill: string
  category: string
  priority: string
  requirement_type: string
  reason: string
  suggested_foundations: string[]
  foundations_already_detected: string[]
  foundations_not_detected: string[]
}

export interface CategoryGap {
  total_job_skills: number
  matched_skills: string[]
  missing_skills: string[]
  coverage_percentage: number | null
}

export interface SkillGapAnalysis {
  summary: SkillGapSummary
  high_priority: SkillGapItem[]
  medium_priority: SkillGapItem[]
  review_priority: SkillGapItem[]
  relevant_strengths: string[]
  additional_skills: string[]
  category_analysis: Record<string, CategoryGap>
  suggested_learning_order: string[]
  limitations: string[]
}

/** Immutable result fields shared by live and saved analysis views. */
export interface MatchResultData {
  job_title: string | null
  overall_score: number | null
  score_status: string
  scoring_version: string
  candidate_skills: string[]
  required_skills: string[]
  preferred_skills: string[]
  unclassified_skills: string[]
  matched_required_skills: string[]
  missing_required_skills: string[]
  matched_preferred_skills: string[]
  missing_preferred_skills: string[]
  matched_unclassified_skills: string[]
  missing_unclassified_skills: string[]
  additional_candidate_skills: string[]
  total_matched_unique_skills: number
  required_skill_coverage: number | null
  preferred_skill_coverage: number | null
  semantic_similarity: number | null
  semantic_component: number | null
  effective_weights: Record<string, number>
  weighted_contributions: Record<string, number>
  experience: ExperienceMatch
  embedding: EmbeddingMetadata
  warnings: string[]
  disclaimer: string
  skill_gap_analysis: SkillGapAnalysis
}

/** Mirrors the backend live MatchAnalysisResponse, including its filename. */
export interface MatchAnalysisResponse extends MatchResultData {
  filename: string
  saved_analysis?: {
    id: string
    created_at: string
  } | null
}
