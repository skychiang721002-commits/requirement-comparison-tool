import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { FileDropzone } from '../components/FileDropzone'
import { MatchCard } from '../components/MatchCard'
import type {
  BatchCompareResponse,
  FilterOptionsResponse,
  ImportPreviewResponse,
} from '../types/api'

interface BatchComparePageProps {
  filters: FilterOptionsResponse
  defaultSemanticWeight: number
}

type ConfidenceFilter = 'all' | 'high' | 'review'

export function BatchComparePage({ filters, defaultSemanticWeight }: BatchComparePageProps) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [sheetName, setSheetName] = useState('')
  const [contentCol, setContentCol] = useState('')
  const [idCol, setIdCol] = useState('')
  const [typeCol, setTypeCol] = useState('')
  const [skipHeadings, setSkipHeadings] = useState(true)
  const [topK, setTopK] = useState(3)
  const [semanticWeight, setSemanticWeight] = useState(defaultSemanticWeight)
  const [sourceProject, setSourceProject] = useState('')
  const [categorySa, setCategorySa] = useState('')

  const [loading, setLoading] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<BatchCompareResponse | null>(null)
  const [selectedRowNumber, setSelectedRowNumber] = useState<number | null>(null)
  const [confidenceFilter, setConfidenceFilter] = useState<ConfidenceFilter>('all')
  const [searchTerm, setSearchTerm] = useState('')

  async function inspectFile(targetFile: File, targetSheet?: string) {
    setError(null)
    try {
      const data = await api.previewFile(targetFile, targetSheet)
      setPreview(data)
      setSheetName(data.selected_sheet)
      setContentCol(data.suggested_mapping.content || data.headers[0] || '')
      setIdCol(data.suggested_mapping.customer_object_id || '')
      setTypeCol(data.suggested_mapping.object_type || '')
    } catch (err) {
      setError(err instanceof Error ? err.message : '無法解析檔案')
    }
  }

  function handleFileSelect(selected: File | null) {
    setFile(selected)
    setResult(null)
    setSelectedRowNumber(null)
    if (selected) {
      void inspectFile(selected)
    } else {
      setPreview(null)
    }
  }

  function buildFormData(): FormData {
    const form = new FormData()
    if (!file) throw new Error('請先選擇 Excel 或 CSV 檔案。')
    form.append('file', file)
    if (sheetName) form.append('sheet_name', sheetName)
    if (contentCol) form.append('content_col', contentCol)
    if (idCol) form.append('id_col', idCol)
    if (typeCol) form.append('type_col', typeCol)
    form.append('skip_headings', String(skipHeadings))
    form.append('top_k', String(topK))
    form.append('semantic_weight', String(semanticWeight))
    form.append('lexical_weight', String(Math.round((1 - semanticWeight) * 100) / 100))
    if (sourceProject) form.append('source_project', sourceProject)
    if (categorySa) form.append('category_sa', categorySa)
    return form
  }

  async function handleRun() {
    setLoading(true)
    setError(null)
    try {
      const data = await api.compareBatch(buildFormData())
      setResult(data)
      setSelectedRowNumber(data.rows[0]?.row_number ?? null)
      setConfidenceFilter('all')
      setSearchTerm('')
    } catch (err) {
      setError(err instanceof Error ? err.message : '批次比對失敗')
    } finally {
      setLoading(false)
    }
  }

  async function handleExport() {
    setExporting(true)
    setError(null)
    try {
      const { blob, filename } = await api.exportBatchExcel(buildFormData())
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(err instanceof Error ? err.message : '匯出失敗')
    } finally {
      setExporting(false)
    }
  }

  const counts = useMemo(() => {
    const rows = result?.rows ?? []
    let high = 0
    for (const r of rows) {
      if ((r.matches[0]?.score ?? 0) >= 0.65) high += 1
    }
    return { all: rows.length, high, review: rows.length - high }
  }, [result])

  const filteredRows = useMemo(() => {
    if (!result) return []
    const needle = searchTerm.trim().toLowerCase()
    return result.rows.filter((row) => {
      const topScore = row.matches[0]?.score ?? 0
      if (confidenceFilter === 'high' && topScore < 0.65) return false
      if (confidenceFilter === 'review' && topScore >= 0.65) return false
      if (needle) {
        const hay = `${row.customer_object_id ?? ''} ${row.query} ${
          row.matches[0]?.requirement.category_sa ?? ''
        }`.toLowerCase()
        if (!hay.includes(needle)) return false
      }
      return true
    })
  }, [result, confidenceFilter, searchTerm])

  const activeRow =
    filteredRows.find((r) => r.row_number === selectedRowNumber) ?? filteredRows[0] ?? null

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h2>批次 Excel 比對</h2>
          <p>
            上傳新客戶需求 Excel / CSV（例如含 A_CustomerObjectID、Specification Analysis、A_ObjectType），
            一鍵比對全表並匯出三頁籤 `.xlsx` 報告。
          </p>
        </div>
      </div>

      <div className="panel stack">
        <FileDropzone
          id="batch-file-input"
          file={file}
          hint="支援 .xlsx、.xlsm、.csv（可試用 sample_data/incoming_customer_req_sample.csv）"
          onFileSelect={handleFileSelect}
        />

        {preview && (
          <>
            <div className="grid-3">
              <div className="field">
                <label htmlFor="batch-sheet">工作表（Sheet）</label>
                <select
                  id="batch-sheet"
                  className="select"
                  value={sheetName}
                  onChange={(e) => {
                    const next = e.target.value
                    setSheetName(next)
                    if (file) void inspectFile(file, next)
                  }}
                >
                  {preview.sheets.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="batch-content-col">需求內文欄位（必填）</label>
                <select
                  id="batch-content-col"
                  className="select"
                  value={contentCol}
                  onChange={(e) => setContentCol(e.target.value)}
                >
                  {preview.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="batch-id-col">需求 ID 欄位（選填）</label>
                <select
                  id="batch-id-col"
                  className="select"
                  value={idCol}
                  onChange={(e) => setIdCol(e.target.value)}
                >
                  <option value="">（無）</option>
                  {preview.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid-3">
              <div className="field">
                <label htmlFor="batch-type-col">物件類型欄位（用於略過 Heading）</label>
                <select
                  id="batch-type-col"
                  className="select"
                  value={typeCol}
                  onChange={(e) => setTypeCol(e.target.value)}
                >
                  <option value="">（無）</option>
                  {preview.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="batch-project-filter">限定歷史案別</label>
                <select
                  id="batch-project-filter"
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
                <label htmlFor="batch-cat-filter">限定分類（SA）</label>
                <select
                  id="batch-cat-filter"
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
            </div>

            <div className="row-between">
              <div className="row" style={{ gap: 18 }}>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={skipHeadings}
                    onChange={(e) => setSkipHeadings(e.target.checked)}
                  />
                  自動略過 Heading 列（並保留章節標題上下文）
                </label>
                <div className="row" style={{ gap: 6 }}>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Top-K</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    className="input"
                    style={{ width: 68 }}
                    value={topK}
                    onChange={(e) => setTopK(Math.max(1, Math.min(10, Number(e.target.value) || 3)))}
                  />
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    語意權重 {Math.round(semanticWeight * 100)}%
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={semanticWeight}
                    onChange={(e) => setSemanticWeight(Number(e.target.value))}
                  />
                </div>
              </div>

              <div className="row">
                <button
                  id="batch-run-btn"
                  type="button"
                  className="btn btn-primary"
                  disabled={loading}
                  onClick={() => void handleRun()}
                >
                  {loading ? '批次比對中...' : `執行批次比對（共 ${preview.total_rows} 列）`}
                </button>
                <button
                  id="batch-export-btn"
                  type="button"
                  className="btn"
                  disabled={exporting}
                  onClick={() => void handleExport()}
                >
                  {exporting ? '產生報告中...' : '匯出 Excel 報告'}
                </button>
              </div>
            </div>
          </>
        )}

        {error && <div className="alert alert-error">{error}</div>}
      </div>

      {result && (
        <>
          <div className="summary-strip">
            <div className="metric-card">
              <div className="metric-label">原始列數</div>
              <div className="metric-value">{result.total_rows}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">已比對需求</div>
              <div className="metric-value">{result.compared_rows}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">略過 Heading</div>
              <div className="metric-value">{result.skipped_headings}</div>
            </div>
            <div className="metric-card">
              <div className="metric-label">歷史資料庫候選</div>
              <div className="metric-value">{result.total_candidates}</div>
            </div>
          </div>

          <div className="panel row-between" style={{ padding: '12px 16px' }}>
            <div className="filter-pills">
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'all' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('all')}
              >
                全部（{counts.all}）
              </button>
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'high' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('high')}
              >
                高相似 ≥65%（{counts.high}）
              </button>
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'review' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('review')}
              >
                待確認 &lt;65%（{counts.review}）
              </button>
            </div>
            <input
              className="input"
              style={{ maxWidth: 280 }}
              placeholder="篩選 ID、內文或分類..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
            />
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>列</th>
                  <th>客戶需求 ID</th>
                  <th>客戶需求內文</th>
                  <th>信心度</th>
                  <th>Top-1 分數</th>
                  <th>推薦分類</th>
                  <th>Q&amp;A</th>
                </tr>
              </thead>
              <tbody>
                {filteredRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                      沒有符合篩選條件的列
                    </td>
                  </tr>
                ) : (
                  filteredRows.map((row) => {
                    const top = row.matches[0]
                    const score = top?.score ?? 0
                    const isSelected = activeRow?.row_number === row.row_number
                    const levelBadge =
                      !top ? (
                        <span className="badge">無</span>
                      ) : score >= 0.65 ? (
                        <span className="badge badge-success">高</span>
                      ) : score >= 0.4 ? (
                        <span className="badge badge-warning">中</span>
                      ) : (
                        <span className="badge">低</span>
                      )
                    return (
                      <tr
                        key={row.row_number}
                        className={`clickable ${isSelected ? 'selected' : ''}`}
                        onClick={() => setSelectedRowNumber(row.row_number)}
                      >
                        <td className="mono">{row.row_number}</td>
                        <td className="mono">{row.customer_object_id || '—'}</td>
                        <td>
                          <div className="truncate-cell">{row.query}</div>
                        </td>
                        <td>{levelBadge}</td>
                        <td className="mono" style={{ fontWeight: 700 }}>
                          {top ? `${(score * 100).toFixed(1)}%` : '無'}
                        </td>
                        <td>
                          {top?.requirement.category_sa ? (
                            <span className="badge badge-success">
                              {top.requirement.category_sa}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{top ? top.requirement.qa_items.length : 0}</td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>

          {activeRow && (
            <div className="stack">
              <div className="panel" style={{ padding: '14px 18px' }}>
                <div className="row" style={{ gap: 8, marginBottom: 6 }}>
                  <span className="badge badge-primary">Excel 第 {activeRow.row_number} 列</span>
                  {activeRow.customer_object_id && (
                    <span className="badge mono">{activeRow.customer_object_id}</span>
                  )}
                  {activeRow.section_heading && (
                    <span className="badge">章節：{activeRow.section_heading}</span>
                  )}
                </div>
                <p style={{ whiteSpace: 'pre-wrap' }}>{activeRow.query}</p>
              </div>
              {activeRow.matches.map((match) => (
                <MatchCard key={match.requirement.id} match={match} />
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}
