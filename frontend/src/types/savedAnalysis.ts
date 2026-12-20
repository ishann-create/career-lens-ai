import type { MatchResultData } from './match'

export interface AnalysisHistoryItem {
  id: string
  job_title: string | null
  overall_match_score: number | null
  required_skill_coverage: number | null
  preferred_skill_coverage: number | null
  created_at: string
}

export interface AnalysisHistoryPage {
  items: AnalysisHistoryItem[]
  page: number
  page_size: number
  total_items: number
  total_pages: number
  has_next: boolean
  has_previous: boolean
}

export interface SavedAnalysisDetail extends MatchResultData {
  id: string
  created_at: string
  snapshot_version: number
}
