import { useState } from 'react'
import { api } from '../api/client'
import { MatchCard } from '../components/MatchCard'
import type { CompareResponse, FilterOptionsResponse } from '../types/api'

interface ComparePageProps {
  filters: FilterOptionsResponse
  defaultSemanticWeight: number
}

const PRESETS = [
  {
    label: '觸控薄手套測試',
    text: 'Capacitive touch test with thin gloves: verify detection using a 10 mm conductive gauge and no false trigger below 8 mm across the full active area.',
  },
  {
    label: '防窺膜 (LCF)',
    text: 'The unit shall allow optional privacy shutter film (LCF) integration without altering PCBA layout or backlight connector.',
  },
  {
    label: 'UTE-80-811 可靠度',
    text: 'Electronic reliability prediction of the PCBA must follow the mission temperature profile defined under standard UTE-80-811.',
  },
  {
    label: '斷電重設黑畫面',
    text: 'After a power interruption reset, the screen stays black with backlight off and restores saved EEPROM settings within 2 seconds.',
  },
]

export function ComparePage({ filters, defaultSemanticWeight }: ComparePageProps) {
  const [query, setQuery] = useState('')
  const [topK, setTopK] = useState(5)
  const [minScore, setMinScore] = useState(0.05)
  const [semanticWeight, setSemanticWeight] = useState(defaultSemanticWeight)
  const [sourceProject, setSourceProject] = useState('')
  const [categorySa, setCategorySa] = useState('')
  const [asil, setAsil] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<CompareResponse | null>(null)

  const lexicalWeight = Math.round((1 - semanticWeight) * 100) / 100

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!query.trim()) {
      setError('請先輸入客戶需求內文。')
      return
    }
    setLoading(true)
    setError(null)
    try {
      const data = await api.compareSingle({
        query: query.trim(),
        top_k: topK,
        min_score: minScore,
        semantic_weight: semanticWeight,
        lexical_weight: lexicalWeight,
        filters: {
          source_project: sourceProject || null,
          category_sa: categorySa || null,
          asil: asil || null,
        },
      })
      setResult(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : '比對失敗')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section>
      <div className="page-header">
        <div>
          <h2>單筆需求比對</h2>
          <p>貼上客戶原始需求（支援英文、法文或雙語），即時查詢最相似的歷史分類與問答紀錄。</p>
        </div>
      </div>

      <div className="split-grid">
        <form className="panel stack" onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="compare-query">客戶需求內文</label>
            <textarea
              id="compare-query"
              className="textarea"
              placeholder="例如：The display panel provides 2560x1440 resolution in landscape mode with a 16:9 ratio..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          <div className="row" style={{ gap: 6 }}>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>範例：</span>
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                className="preset-btn"
                onClick={() => setQuery(p.text)}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="field">
            <div className="row-between">
              <label htmlFor="semantic-weight">混合權重（語意 vs. BM25）</label>
              <span className="mono" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                {Math.round(semanticWeight * 100)}% / {Math.round(lexicalWeight * 100)}%
              </span>
            </div>
            <input
              id="semantic-weight"
              type="range"
              className="range-input"
              min={0}
              max={1}
              step={0.05}
              value={semanticWeight}
              onChange={(e) => setSemanticWeight(Number(e.target.value))}
            />
          </div>

          <div className="grid-2">
            <div className="field">
              <label htmlFor="top-k">顯示筆數（Top-K）</label>
              <input
                id="top-k"
                type="number"
                min={1}
                max={20}
                className="input"
                value={topK}
                onChange={(e) => setTopK(Math.max(1, Math.min(20, Number(e.target.value) || 5)))}
              />
            </div>
            <div className="field">
              <label htmlFor="min-score">最低分數門檻</label>
              <input
                id="min-score"
                type="number"
                min={0}
                max={1}
                step={0.05}
                className="input"
                value={minScore}
                onChange={(e) => setMinScore(Math.max(0, Math.min(1, Number(e.target.value) || 0)))}
              />
            </div>
          </div>

          <div className="grid-3">
            <div className="field">
              <label htmlFor="filter-project">歷史案別</label>
              <select
                id="filter-project"
                className="select"
                value={sourceProject}
                onChange={(e) => setSourceProject(e.target.value)}
              >
                <option value="">全部</option>
                {filters.source_projects.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="filter-category">分類（SA）</label>
              <select
                id="filter-category"
                className="select"
                value={categorySa}
                onChange={(e) => setCategorySa(e.target.value)}
              >
                <option value="">全部</option>
                {filters.categories_sa.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="filter-asil">ASIL</label>
              <select
                id="filter-asil"
                className="select"
                value={asil}
                onChange={(e) => setAsil(e.target.value)}
              >
                <option value="">全部</option>
                {filters.asils.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {error && <div className="alert alert-error">{error}</div>}

          <button
            id="run-compare-btn"
            type="submit"
            className="btn btn-primary"
            disabled={loading}
          >
            {loading ? '比對中...' : '開始相似度比對'}
          </button>
        </form>

        <div className="stack">
          {!result && (
            <div className="empty-state">
              <h3>準備好進行比對</h3>
              <p>
                在左側貼上客戶需求內文（或點選上方範例），點擊「開始相似度比對」。
                若資料庫尚無資料，請先至「匯入 SA 資料庫」分頁匯入歷史 Excel / CSV。
              </p>
            </div>
          )}

          {result && (
            <>
              <div className="panel row-between" style={{ padding: '12px 16px' }}>
                <div className="row" style={{ gap: 10 }}>
                  <span style={{ fontWeight: 600 }}>
                    找到 {result.matches.length} 筆相似需求
                  </span>
                  <span className="badge">候選總數：{result.total_candidates}</span>
                  <span className="badge mono">{result.embedding_model}</span>
                </div>
                <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  權重：{Math.round(result.semantic_weight * 100)}% 語意 /{' '}
                  {Math.round(result.lexical_weight * 100)}% BM25
                </span>
              </div>

              {result.matches.length === 0 ? (
                <div className="empty-state">
                  <h3>沒有符合門檻的結果</h3>
                  <p>請嘗試降低最低分數門檻、清除篩選條件，或確認歷史資料庫已匯入需求。</p>
                </div>
              ) : (
                result.matches.map((match) => (
                  <MatchCard key={match.requirement.id} match={match} />
                ))
              )}
            </>
          )}
        </div>
      </div>
    </section>
  )
}
