import type { MatchResultData } from '../types/match'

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

export type ScoreMetricId = 'required' | 'preferred' | 'semantic'

export interface ScoreMetricDetails {
  id: ScoreMetricId
  label: string
  input: number | null
  rawCosine: number | null
  effectiveWeight: number | null
  contribution: number | null
}

export interface ContributionChartData {
  available: boolean
  metrics: ScoreMetricDetails[]
  contributionTotal: number
  remainingCapacity: number | null
  unavailableReason?: string
}

export interface SkillDistribution {
  available: boolean
  matched: number | null
  requiredGaps: number | null
  preferredGaps: number | null
  total: number | null
  unclassifiedExcluded: number | null
}

const scoreMetricLabels: Record<ScoreMetricId, string> = {
  required: 'Required skill coverage',
  preferred: 'Preferred skill coverage',
  semantic: 'Semantic similarity',
}

/** Join backend component inputs with its returned weights and contributions. */
export function getScoreMetricDetails(result: MatchResultData): ScoreMetricDetails[] {
  const metrics: ScoreMetricId[] = ['required', 'preferred', 'semantic']
  const inputs: Record<ScoreMetricId, number | null> = {
    required: result.required_skill_coverage,
    preferred: result.preferred_skill_coverage,
    semantic: result.semantic_component,
  }

  return metrics.map((id) => ({
    id,
    label: scoreMetricLabels[id],
    input: inputs[id],
    rawCosine: id === 'semantic' ? result.semantic_similarity : null,
    effectiveWeight: Number.isFinite(result.effective_weights[id]) ? result.effective_weights[id] : null,
    contribution: Number.isFinite(result.weighted_contributions[id]) ? result.weighted_contributions[id] : null,
  }))
}

/** Only show a complete, internally consistent contribution breakdown. */
export function getContributionChartData(result: MatchResultData): ContributionChartData {
  const allMetrics = getScoreMetricDetails(result)
  const contributionKeys = Object.keys(result.weighted_contributions)
  const weightKeys = Object.keys(result.effective_weights)
  const supportedIds = new Set<ScoreMetricId>(['required', 'preferred', 'semantic'])
  const keysMatch = contributionKeys.length > 0
    && contributionKeys.length === weightKeys.length
    && contributionKeys.every((key) => weightKeys.includes(key) && supportedIds.has(key as ScoreMetricId))
  const metrics = allMetrics.filter((metric) => contributionKeys.includes(metric.id))
  const contributionTotal = metrics.reduce((sum, metric) => sum + (metric.contribution ?? 0), 0)

  if (result.overall_score === null) {
    return { available: false, metrics, contributionTotal, remainingCapacity: null, unavailableReason: 'An overall score was not calculated for this analysis.' }
  }
  if (!keysMatch || metrics.length !== contributionKeys.length || metrics.some((metric) => (
    metric.input === null
    || metric.effectiveWeight === null
    || metric.contribution === null
    || metric.contribution < 0
    || metric.effectiveWeight < 0
  ))) {
    return { available: false, metrics, contributionTotal, remainingCapacity: null, unavailableReason: 'Complete score contribution metadata was not returned by the backend.' }
  }
  if (Math.abs(contributionTotal - result.overall_score) > 0.02 || contributionTotal > 100.02) {
    return { available: false, metrics, contributionTotal, remainingCapacity: null, unavailableReason: 'The backend score and contribution values do not reconcile within its two-decimal rounding tolerance.' }
  }

  return {
    available: true,
    metrics,
    contributionTotal,
    remainingCapacity: contributionTotal <= 100 ? Math.max(0, 100 - contributionTotal) : null,
  }
}

/** Create a mutually exclusive partition of classified skills; required wins if repeated. */
export function getSkillDistribution(result: MatchResultData): SkillDistribution {
  const data = result as unknown as Record<string, unknown>
  const arrayKeys = [
    'required_skills', 'preferred_skills', 'unclassified_skills',
    'matched_required_skills', 'missing_required_skills',
    'matched_preferred_skills', 'missing_preferred_skills',
  ]
  if (!arrayKeys.every((key) => Array.isArray(data[key]) && (data[key] as unknown[]).every((item) => typeof item === 'string'))) {
    return { available: false, matched: null, requiredGaps: null, preferredGaps: null, total: null, unclassifiedExcluded: null }
  }

  const required = uniqueSkills(result.required_skills)
  const requiredKeys = normalizedSet(required)
  const preferred = uniqueSkills(result.preferred_skills).filter((skill) => !requiredKeys.has(skill.toLowerCase()))
  const matchedRequired = normalizedSet(result.matched_required_skills)
  const missingRequired = normalizedSet(result.missing_required_skills)
  const matchedPreferred = normalizedSet(result.matched_preferred_skills)
  const missingPreferred = normalizedSet(result.missing_preferred_skills)
  const requiredPartitionIsComplete = required.every((skill) => matchedRequired.has(skill.toLowerCase()) !== missingRequired.has(skill.toLowerCase()))
  const preferredPartitionIsComplete = preferred.every((skill) => matchedPreferred.has(skill.toLowerCase()) !== missingPreferred.has(skill.toLowerCase()))
  if (!requiredPartitionIsComplete || !preferredPartitionIsComplete) {
    return { available: false, matched: null, requiredGaps: null, preferredGaps: null, total: null, unclassifiedExcluded: null }
  }
  const matchedRequiredCount = required.filter((skill) => matchedRequired.has(skill.toLowerCase())).length
  const requiredGaps = required.filter((skill) => missingRequired.has(skill.toLowerCase())).length
  const matchedPreferredCount = preferred.filter((skill) => matchedPreferred.has(skill.toLowerCase())).length
  const preferredGaps = preferred.filter((skill) => missingPreferred.has(skill.toLowerCase())).length
  const matched = matchedRequiredCount + matchedPreferredCount
  const total = required.length + preferred.length

  return {
    available: true,
    matched,
    requiredGaps,
    preferredGaps,
    total,
    unclassifiedExcluded: uniqueSkills(result.unclassified_skills).length,
  }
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
export function buildSkillComparisonRows(result: MatchResultData): SkillComparisonRow[] {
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
export function getSkillSummaryCounts(result: MatchResultData): SkillSummaryCounts {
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
export function getNextStepSkills(result: MatchResultData): { required: string[]; preferred: string[] } {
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

  function prioritize(priorityOrder: string[], allGaps: string[]): string[] {
    const gapKeys = normalizedSet(allGaps)
    return uniqueSkills([
      ...priorityOrder.filter((skill) => gapKeys.has(skill.toLowerCase())),
      ...sortSkills(allGaps.filter((skill) => !priorityOrder.some(
        (prioritySkill) => prioritySkill.toLowerCase() === skill.toLowerCase(),
      ))),
    ])
  }

  return {
    required: prioritize(orderedRequired, requiredGaps),
    preferred: prioritize(orderedPreferred, preferredGaps),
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
