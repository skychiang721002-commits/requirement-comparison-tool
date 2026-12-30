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
  hasSpecDiff = false,
  rawScore = null,
}: ScoreBadgeProps) {
  const pct = Math.round(score * 1000) / 10
  const semPct = Math.round(semanticScore * 1000) / 10
  const lexPct = Math.round(lexicalScore * 1000) / 10

  const tone = hasSpecDiff
    ? 'score-diff'
    : score >= 0.65
      ? 'score-high'
      : score >= 0.35
        ? 'score-mid'
        : 'score-low'
  const barColor = hasSpecDiff
    ? '#c2410c'
    : score >= 0.65
      ? '#047857'
      : score >= 0.35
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
      {hasSpecDiff && rawScore != null && rawScore > score && (
        <div className="score-sub" style={{ color: '#c2410c', fontWeight: 600 }}>
          原文 {(rawScore * 100).toFixed(0)}% · 數值降級
        </div>
      )}
    </div>
  )
}
