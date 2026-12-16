import type { CategoryGap, MatchAnalysisResponse, SkillGapItem } from '../types/match'

export type GapRequirement = 'required' | 'preferred' | 'unclear'

export interface SkillGapEntry {
  id: string
  skill: string
  requirement: GapRequirement
  priority: string
  category: string | null
  reason: string | null
}

const categoryLabels: Record<string, string> = {
  programming_languages: 'Programming languages',
  frontend: 'Frontend development',
  backend: 'Backend development',
  databases: 'Databases',
  cloud: 'Cloud',
  devops: 'DevOps',
  ai_ml: 'AI and machine learning',
  data_science: 'Data science',
  tools: 'Tools',
  mobile_development: 'Mobile development',
  testing: 'Testing',
  operating_systems: 'Operating systems',
}

function normalize(skill: string): string {
  return skill.trim().toLocaleLowerCase()
}

function metadataBySkill(items: SkillGapItem[] | undefined): Map<string, SkillGapItem> {
  return new Map((Array.isArray(items) ? items : []).map((item) => [normalize(item.skill), item]))
}

/** Build a stable gap list from the backend's classified missing-skill arrays. */
export function getSkillGaps(result: MatchAnalysisResponse): { available: boolean; gaps: SkillGapEntry[] } {
  const required = result.missing_required_skills
  const preferred = result.missing_preferred_skills
  const unclear = result.missing_unclassified_skills
  const hasClassificationData = [required, preferred, unclear].every(Array.isArray)
  if (!hasClassificationData) return { available: false, gaps: [] }

  const matched = new Set([
    ...(Array.isArray(result.matched_required_skills) ? result.matched_required_skills : []),
    ...(Array.isArray(result.matched_preferred_skills) ? result.matched_preferred_skills : []),
    ...(Array.isArray(result.matched_unclassified_skills) ? result.matched_unclassified_skills : []),
  ].map(normalize))
  const analysis = result.skill_gap_analysis
  const metadata = {
    required: metadataBySkill(analysis?.high_priority),
    preferred: metadataBySkill(analysis?.medium_priority),
    unclear: metadataBySkill(analysis?.review_priority),
  }

  const unique = new Map<string, SkillGapEntry>()
  const groups: { skills: string[] | undefined; requirement: GapRequirement; priority: string }[] = [
    { skills: required, requirement: 'required', priority: 'high' },
    { skills: preferred, requirement: 'preferred', priority: 'medium' },
    { skills: unclear, requirement: 'unclear', priority: 'review' },
  ]

  for (const group of groups) {
    for (const skill of (Array.isArray(group.skills) ? group.skills : [])) {
      const key = normalize(skill)
      if (!key || matched.has(key) || unique.has(key)) continue
      const item = metadata[group.requirement].get(key)
      unique.set(key, {
        id: `${group.requirement}:${key}`,
        skill: item?.skill?.trim() || skill.trim(),
        requirement: group.requirement,
        priority: item?.priority || group.priority,
        category: item?.category?.trim() || null,
        reason: item?.reason?.trim() || null,
      })
    }
  }

  return { available: true, gaps: [...unique.values()] }
}

export function getCategoryLabel(category: string): string {
  return categoryLabels[category] ?? `Unknown category · ${category}`
}

export interface CategoryCoverageRow {
  id: string
  label: string
  matched: number
  total: number
  percentage: number
}

/** Derive category coverage only from backend job-skill category totals. */
export function getCategoryCoverage(result: MatchAnalysisResponse): CategoryCoverageRow[] | null {
  const categories = result.skill_gap_analysis?.category_analysis
  if (!categories || typeof categories !== 'object') return null

  return Object.entries(categories).flatMap(([id, category]: [string, CategoryGap]) => {
    const total = Number.isFinite(category?.total_job_skills) ? Math.max(0, category.total_job_skills) : 0
    if (total === 0 || !Array.isArray(category?.matched_skills)) return []
    const matched = Math.min(total, category.matched_skills.length)
    return [{ id, label: getCategoryLabel(id), matched, total, percentage: (matched / total) * 100 }]
  }).sort((a, b) => a.label.localeCompare(b.label))
}
