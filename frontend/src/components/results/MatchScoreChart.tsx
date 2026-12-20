import { formatPercentage } from '../../lib/resultsUtils'

interface MatchScoreChartProps {
  score: number | null
}

const RADIUS = 73
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

export function MatchScoreChart({ score }: MatchScoreChartProps) {
  const isAvailable = score !== null && Number.isFinite(score)
  if (!isAvailable) {
    return (
      <div className="max-w-xs rounded-xl bg-subtle p-4 text-center text-sm">
        <p className="font-semibold text-heading">Insufficient information to score</p>
        <p className="mt-2 text-secondary">
          Check the match breakdown below. If no skills were classified, start a new
          analysis with the full job description. Use headings such as “Required skills”
          and “Preferred skills” where the listing makes that distinction.
        </p>
      </div>
    )
  }
  const safeScore = Math.min(100, Math.max(0, score))
  const dashOffset = CIRCUMFERENCE * (1 - safeScore / 100)
  const accessibleDescription = `Estimated match: ${formatPercentage(score)}. This is an estimate of resume alignment with the job description, not a hiring outcome prediction.`

  return (
    <figure className="flex flex-col items-center text-center">
      <svg viewBox="0 0 180 180" className="size-40 sm:size-44" role="img" aria-labelledby="match-score-title match-score-description">
        <title id="match-score-title">Estimated match</title>
        <desc id="match-score-description">{accessibleDescription}</desc>
        <g transform="rotate(-90 90 90)">
          <circle cx="90" cy="90" r={RADIUS} fill="none" stroke="var(--cl-subtle)" strokeWidth="10" />
          {safeScore > 0 && (
            <circle
              cx="90"
              cy="90"
              r={RADIUS}
              fill="none"
              stroke="var(--cl-accent)"
              strokeWidth="10"
              strokeLinecap="round"
              strokeDasharray={CIRCUMFERENCE}
              strokeDashoffset={dashOffset}
              className="transition-[stroke-dashoffset] duration-500 motion-reduce:transition-none"
            />
          )}
        </g>
        <text x="90" y="85" textAnchor="middle" className="fill-heading text-[30px] font-semibold tabular-nums">
          {formatPercentage(score)}
        </text>
        <text x="90" y="108" textAnchor="middle" className="fill-muted text-[11px]">Estimated match</text>
      </svg>
    </figure>
  )
}
