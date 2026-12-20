import { getScoreMetricDetails } from '../../lib/resultsUtils'
import type { AnalysisPdfReport } from './pdfTypes'
import type { CareerReportData } from './CareerReport'

function dateLabel(value: string | undefined): string {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Not recorded'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function buildAdvice(report: AnalysisPdfReport): string | undefined {
  const { result } = report
  const requiredGaps = uniqueSkillsInPriorityOrder(
    result.missing_required_skills,
    result.skill_gap_analysis.high_priority,
    'required',
  )
  const preferredGaps = uniqueSkillsInPriorityOrder(
    result.missing_preferred_skills,
    result.skill_gap_analysis.medium_priority,
    'preferred',
  )
  if (requiredGaps.length === 0 && preferredGaps.length === 0) return undefined

  const list = (skills: string[]) => {
    const visible = skills.slice(0, 3).join(', ')
    const remaining = skills.length - 3
    return remaining > 0 ? `${visible}, and ${remaining} more` : visible
  }
  const requiredAdvice = requiredGaps.length > 0
    ? `Review required skills not detected in the resume text first: ${list(requiredGaps)}. Add a specific example only where it accurately reflects your experience; otherwise, keep the item as a learning goal.`
    : 'No required skill gaps were reported.'
  const preferredAdvice = preferredGaps.length > 0
    ? ` Preferred skills to review after that: ${list(preferredGaps)}. Add evidence only when it is accurate.`
    : ''
  return `${requiredAdvice}${preferredAdvice}`
}

function uniqueSkillsInPriorityOrder(
  gaps: string[],
  priorityItems: AnalysisPdfReport['result']['skill_gap_analysis']['high_priority'],
  requirement: 'required' | 'preferred',
): string[] {
  const allowed = new Set(gaps.map((skill) => skill.trim().toLowerCase()))
  const result: string[] = []
  const seen = new Set<string>()
  const add = (skill: string) => {
    const key = skill.trim().toLowerCase()
    if (allowed.has(key) && !seen.has(key)) {
      seen.add(key)
      result.push(skill.trim())
    }
  }
  priorityItems
    .filter((item) => item.requirement_type === requirement)
    .forEach((item) => add(item.skill))
  gaps.forEach(add)
  return result
}

/** Map validated analysis fields into the visual template's narrow PDF contract. */
export function toCareerReportData(report: AnalysisPdfReport): CareerReportData {
  const { result } = report
  return {
    role: result.job_title?.trim() || 'Untitled role',
    analyzed: dateLabel(report.analysisCreatedAt),
    exported: dateLabel(report.generatedAt),
    score: result.overall_score,
    required: {
      coverage: result.required_skill_coverage,
      matched: [...result.matched_required_skills],
      undetected: [...result.missing_required_skills],
    },
    preferred: {
      coverage: result.preferred_skill_coverage,
      matched: [...result.matched_preferred_skills],
      undetected: [...result.missing_preferred_skills],
    },
    cosine: result.semantic_similarity,
    version: result.scoring_version,
    factors: getScoreMetricDetails(result).map((metric) => ({
      name: metric.label,
      weightPercent: metric.effectiveWeight === null ? null : metric.effectiveWeight * 100,
      inputPercent: metric.input,
      points: metric.contribution,
    })),
    advice: buildAdvice(report),
  }
}
