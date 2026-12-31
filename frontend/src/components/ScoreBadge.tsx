interface ScoreBadgeProps {
  score: number
  semanticScore: number
  lexicalScore: number
  hasSpecDiff?: boolean
  rawScore?: number | null
}

export function ScoreBadge({
  score,
  semanticScore,
  lexicalScore,
  hasSpecDiff: _hasSpecDiff = false,
  rawScore: _rawScore = null,
}: ScoreBadgeProps) {
  void _hasSpecDiff
  void _rawScore
  const pct = Math.round(score * 1000) / 10
  const semPct = Math.round(semanticScore * 1000) / 10
  const lexPct = Math.round(lexicalScore * 1000) / 10

  const tone =
    score >= 0.8
      ? 'score-high'
      : score >= 0.75
        ? 'score-mid'
        : 'score-low'
  const barColor =
    score >= 0.8
      ? '#047857'
      : score >= 0.75
        ? '#1d4ed8'
        : '#94a3b8'

  return (
    <div className="score-box">
      <div className="score-main">
        <span className={`score-value ${tone}`}>{pct.toFixed(1)}%</span>
      </div>
      <div className="score-bar-track" aria-hidden="true">
        <div
          className="score-bar-fill"
          style={{ width: `${Math.min(100, Math.max(0, pct))}%`, background: barColor }}
        />
      </div>
      <div className="score-sub">
        語意 {semPct.toFixed(0)}% · BM25 {lexPct.toFixed(0)}%
      </div>
    </div>
  )
}
