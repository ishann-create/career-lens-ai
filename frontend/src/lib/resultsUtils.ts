import type { MatchAnalysisResponse } from '../types/match'

export type SkillRequirement = 'required' | 'preferred'
export type SkillResumeStatus = 'matched' | 'not_detected'
export type SkillFilter = 'all' | 'matched' | 'required-gaps' | 'preferred-gaps'

export interface SkillComparisonRow {
  skill: string
  requirement: SkillRequirement
  status: SkillResumeStatus
}

export interface SkillSummaryCounts {
  matched: number | null
  missingRequired: number | null
  missingPreferred: number | null
}

function uniqueSkills(skills: readonly string[]): string[] {
  const seen = new Set<string>()
  const unique: string[] = []

  for (const skill of skills) {
    const cleanedSkill = skill.trim()
    const key = cleanedSkill.toLowerCase()
    if (!cleanedSkill || seen.has(key)) continue
    seen.add(key)
    unique.push(cleanedSkill)
  }

  return unique
}

function sortSkills(skills: string[]): string[] {
  return skills.sort((first, second) => {
    const left = first.toLowerCase()
    const right = second.toLowerCase()
    if (left < right) return -1
    if (left > right) return 1
    return first < second ? -1 : first > second ? 1 : 0
  })
}

function normalizedSet(skills: readonly string[]): Set<string> {
  return new Set(uniqueSkills(skills).map((skill) => skill.toLowerCase()))
}

/** Build one deterministic row per skill, giving required classification precedence. */
export function buildSkillComparisonRows(result: MatchAnalysisResponse): SkillComparisonRow[] {
  const matchedRequired = normalizedSet(result.matched_required_skills)
  const missingRequired = normalizedSet(result.missing_required_skills)
  const matchedPreferred = normalizedSet(result.matched_preferred_skills)
  const missingPreferred = normalizedSet(result.missing_preferred_skills)
  const rows: SkillComparisonRow[] = []
  const seen = new Set<string>()

  function addRows(skills: readonly string[], requirement: SkillRequirement, matched: Set<string>, missing: Set<string>) {
    for (const skill of uniqueSkills(skills)) {
      const key = skill.toLowerCase()
      if (seen.has(key)) continue
      if (!matched.has(key) && !missing.has(key)) continue
      seen.add(key)
      rows.push({ skill, requirement, status: matched.has(key) ? 'matched' : 'not_detected' })
    }
  }

  addRows(result.required_skills, 'required', matchedRequired, missingRequired)
  addRows(result.preferred_skills, 'preferred', matchedPreferred, missingPreferred)

  const requiredRows = sortSkills(rows.filter((row) => row.requirement === 'required').map((row) => row.skill))
  const preferredRows = sortSkills(rows.filter((row) => row.requirement === 'preferred').map((row) => row.skill))
  const byName = new Map(rows.map((row) => [row.skill.toLowerCase(), row]))
  return [
    ...requiredRows.map((skill) => byName.get(skill.toLowerCase())),
    ...preferredRows.map((skill) => byName.get(skill.toLowerCase())),
  ].filter((row): row is SkillComparisonRow => row !== undefined)
}

/** Count unique skill names while preserving the backend's classification lists. */
export function getSkillSummaryCounts(result: MatchAnalysisResponse): SkillSummaryCounts {
  return {
    matched: uniqueSkills([
      ...result.matched_required_skills,
      ...result.matched_preferred_skills,
      ...result.matched_unclassified_skills,
    ]).length,
    missingRequired: uniqueSkills(result.missing_required_skills).length,
    missingPreferred: uniqueSkills(result.missing_preferred_skills).length,
  }
}

export function countSkillFilter(rows: readonly SkillComparisonRow[], filter: SkillFilter): number {
  return rows.filter((row) => {
    if (filter === 'matched') return row.status === 'matched'
    if (filter === 'required-gaps') return row.requirement === 'required' && row.status === 'not_detected'
    if (filter === 'preferred-gaps') return row.requirement === 'preferred' && row.status === 'not_detected'
    return true
  }).length
}

export function filterSkills(
  rows: readonly SkillComparisonRow[],
  filter: SkillFilter,
  query: string,
): SkillComparisonRow[] {
  const normalizedQuery = query.trim().toLowerCase()
  return rows.filter((row) => {
    const matchesFilter = filter === 'all'
      || (filter === 'matched' && row.status === 'matched')
      || (filter === 'required-gaps' && row.requirement === 'required' && row.status === 'not_detected')
      || (filter === 'preferred-gaps' && row.requirement === 'preferred' && row.status === 'not_detected')
    return matchesFilter && (!normalizedQuery || row.skill.toLowerCase().includes(normalizedQuery))
  })
}

/** Order rule-based next steps by backend priority, then by the API gap lists. */
export function getNextStepSkills(result: MatchAnalysisResponse): { required: string[]; preferred: string[] } {
  const requiredGaps = uniqueSkills(result.missing_required_skills)
  const preferredGaps = uniqueSkills(result.missing_preferred_skills)
  const requiredKeys = normalizedSet(requiredGaps)
  const preferredKeys = normalizedSet(preferredGaps)
  const orderedRequired = result.skill_gap_analysis.high_priority
    .filter((item) => item.requirement_type === 'required' && requiredKeys.has(item.skill.toLowerCase()))
    .map((item) => item.skill)
  const orderedPreferred = result.skill_gap_analysis.medium_priority
    .filter((item) => item.requirement_type === 'preferred' && preferredKeys.has(item.skill.toLowerCase()))
    .map((item) => item.skill)

  return {
    required: sortSkills(uniqueSkills([...orderedRequired, ...requiredGaps])),
    preferred: sortSkills(uniqueSkills([...orderedPreferred, ...preferredGaps])),
  }
}

export function formatPercentage(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return 'Unavailable'
  return `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}%`
}

export function formatCosineSimilarity(value: number | null): string {
  if (value === null || !Number.isFinite(value)) return 'Unavailable'
  return value.toFixed(3)
}
