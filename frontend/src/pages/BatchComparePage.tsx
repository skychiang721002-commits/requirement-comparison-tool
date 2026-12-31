import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import { FileDropzone } from '../components/FileDropzone'
import { JobProgressCard } from '../components/JobProgressCard'
import { MatchCard } from '../components/MatchCard'
import type {
  BatchCompareResponse,
  FilterOptionsResponse,
  ImportPreviewResponse,
  JobStatusResponse,
} from '../types/api'

interface BatchComparePageProps {
  filters: FilterOptionsResponse
  defaultSemanticWeight: number
}

type ConfidenceFilter = 'all' | 'high' | 'medium' | 'low' | 'spec_diff'

type MatchLevel = 'High' | 'Medium' | 'Low' | 'None'

function getMatchLevel(top: BatchCompareResponse['rows'][number]['matches'][number] | undefined): MatchLevel {
  if (!top) return 'None'
  if (top.match_stage === 'id_exact' || top.match_stage === 'bm25_exact' || top.score >= 0.8) {
    return 'High'
  }
  if (top.score >= 0.75) return 'Medium'
  return 'Low'
}

function isJobActive(job: JobStatusResponse | null): boolean {
  return job !== null && (job.status === 'queued' || job.status === 'running')
}

export function BatchComparePage({ filters, defaultSemanticWeight }: BatchComparePageProps) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [sheetName, setSheetName] = useState('')
  const [contentCol, setContentCol] = useState('')
  const [idCol, setIdCol] = useState('')
  const [typeCol, setTypeCol] = useState('')
  const [skipHeadings, setSkipHeadings] = useState(true)
  const [topK, setTopK] = useState(3)
  const [compareMode, setCompareMode] = useState<'staged' | 'hybrid'>('staged')
  const [semanticWeight, setSemanticWeight] = useState(defaultSemanticWeight)
  const [sourceProject, setSourceProject] = useState('')
  const [categorySa, setCategorySa] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [activeJob, setActiveJob] = useState<JobStatusResponse | null>(null)
  const [completedJobId, setCompletedJobId] = useState<string | null>(null)
  const [paramsChanged, setParamsChanged] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<BatchCompareResponse | null>(null)
  const [selectedRowNumber, setSelectedRowNumber] = useState<number | null>(null)
  const [confidenceFilter, setConfidenceFilter] = useState<ConfidenceFilter>('all')
  const [searchTerm, setSearchTerm] = useState('')

  const pendingAutoExportRef = useRef(false)
  const handledJobIdsRef = useRef<Set<string>>(new Set())
  const jobRunning = isJobActive(activeJob)

  function downloadBlob(blob: Blob, filename: string) {
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  }

  async function downloadFromJob(jobId: string) {
    setExporting(true)
    try {
      const { blob, filename } = await api.exportJobExcel(jobId)
      downloadBlob(blob, filename)
    } catch (err) {
      setError(err instanceof Error ? err.message : '匯出失敗')
    } finally {
      setExporting(false)
    }
  }

  useEffect(() => {
    // Reattach to any active batch compare job after a browser refresh.
    void api
      .listJobs()
      .then((jobs) => {
        const ongoing = jobs.find(
          (j) =>
            j.job_type === 'batch_compare' && (j.status === 'queued' || j.status === 'running'),
        )
        if (ongoing) {
          setActiveJob(ongoing)
        }
      })
      .catch(() => {
        // ignore startup failure
      })
  }, [])

  useEffect(() => {
    if (!activeJob || !isJobActive(activeJob)) {
      return
    }
    const jobId = activeJob.job_id
    let cancelled = false

    const poll = async () => {
      try {
        const updated = await api.getJob(jobId)
        if (cancelled) return
        setActiveJob(updated)
        if (!isJobActive(updated) && !handledJobIdsRef.current.has(updated.job_id)) {
          handledJobIdsRef.current.add(updated.job_id)
          setCancelling(false)
          if (updated.status === 'failed') {
            pendingAutoExportRef.current = false
            setError(updated.error || updated.message || '批次比對失敗')
          } else if (updated.status === 'cancelled') {
            pendingAutoExportRef.current = false
          } else if (updated.status === 'completed' && updated.result) {
            const data = updated.result as unknown as BatchCompareResponse
            setResult(data)
            setSelectedRowNumber(data.rows[0]?.row_number ?? null)
            setConfidenceFilter('all')
            setSearchTerm('')
            setCompletedJobId(updated.job_id)
            setParamsChanged(false)
            if (pendingAutoExportRef.current) {
              pendingAutoExportRef.current = false
              void downloadFromJob(updated.job_id)
            }
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '查詢比對進度失敗')
        }
      }
    }

    const timer = window.setInterval(() => {
      void poll()
    }, 750)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [activeJob])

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
    setCompletedJobId(null)
    setParamsChanged(true)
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
    form.append('compare_mode', compareMode)
    form.append('semantic_weight', String(semanticWeight))
    form.append('lexical_weight', String(Math.round((1 - semanticWeight) * 100) / 100))
    if (sourceProject) form.append('source_project', sourceProject)
    if (categorySa) form.append('category_sa', categorySa)
    return form
  }

  async function handleRun() {
    setSubmitting(true)
    setError(null)
    pendingAutoExportRef.current = false
    try {
      const job = await api.compareBatchAsync(buildFormData())
      setActiveJob(job)
    } catch (err) {
      setError(err instanceof Error ? err.message : '批次比對啟動失敗')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleExport() {
    setError(null)
    if (completedJobId && !paramsChanged) {
      await downloadFromJob(completedJobId)
      return
    }
    setSubmitting(true)
    pendingAutoExportRef.current = true
    try {
      const job = await api.compareBatchAsync(buildFormData())
      setActiveJob(job)
    } catch (err) {
      pendingAutoExportRef.current = false
      setError(err instanceof Error ? err.message : '匯出啟動失敗')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCancelJob() {
    if (!activeJob) return
    setCancelling(true)
    pendingAutoExportRef.current = false
    try {
      const updated = await api.cancelJob(activeJob.job_id)
      setActiveJob(updated)
    } catch (err) {
      setError(err instanceof Error ? err.message : '中止任務失敗')
      setCancelling(false)
    }
  }

  const counts = useMemo(() => {
    const rows = result?.rows ?? []
    let high = 0
    let medium = 0
    let low = 0
    let specDiff = 0
    for (const r of rows) {
      const top = r.matches[0]
      const level = getMatchLevel(top)
      if (level === 'High') high += 1
      else if (level === 'Medium') medium += 1
      else if (level === 'Low') low += 1
      if (top?.has_spec_diff) specDiff += 1
    }
    return { all: rows.length, high, medium, low, specDiff }
  }, [result])

  const filteredRows = useMemo(() => {
    if (!result) return []
    const needle = searchTerm.trim().toLowerCase()
    return result.rows.filter((row) => {
      const top = row.matches[0]
      const level = getMatchLevel(top)
      const isDiff = Boolean(top?.has_spec_diff)
      if (confidenceFilter === 'high' && level !== 'High') return false
      if (confidenceFilter === 'medium' && level !== 'Medium') return false
      if (confidenceFilter === 'low' && level !== 'Low') return false
      if (confidenceFilter === 'spec_diff' && !isDiff) return false
      if (needle) {
        const hay = `${row.customer_object_id ?? ''} ${row.query} ${
          top?.requirement.category_sa ?? ''
        } ${top?.spec_diff_summary ?? ''}`.toLowerCase()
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
            一鍵比對全表並可直接匯出三頁籤 `.xlsx` 報告（不需重算）。
          </p>
        </div>
      </div>

      {activeJob && (
        <JobProgressCard
          job={activeJob}
          onCancel={jobRunning ? () => void handleCancelJob() : undefined}
          cancelling={cancelling}
          onDismiss={!jobRunning ? () => setActiveJob(null) : undefined}
        />
      )}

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
                    setParamsChanged(true)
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
                  onChange={(e) => {
                    setContentCol(e.target.value)
                    setParamsChanged(true)
                  }}
                >
                  {preview.headers.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="batch-id-col">客戶 ID 欄位（選填）</label>
                <select
                  id="batch-id-col"
                  className="select"
                  value={idCol}
                  onChange={(e) => {
                    setIdCol(e.target.value)
                    setParamsChanged(true)
                  }}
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
                  onChange={(e) => {
                    setTypeCol(e.target.value)
                    setParamsChanged(true)
                  }}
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
                  onChange={(e) => {
                    setSourceProject(e.target.value)
                    setParamsChanged(true)
                  }}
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
                <label htmlFor="batch-cat-filter">限定分類（Domain Owner）</label>
                <select
                  id="batch-cat-filter"
                  className="select"
                  value={categorySa}
                  onChange={(e) => {
                    setCategorySa(e.target.value)
                    setParamsChanged(true)
                  }}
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
                    onChange={(e) => {
                      setSkipHeadings(e.target.checked)
                      setParamsChanged(true)
                    }}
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
                    onChange={(e) => {
                      setTopK(Math.max(1, Math.min(10, Number(e.target.value) || 3)))
                      setParamsChanged(true)
                    }}
                  />
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>比對模式</span>
                  <select
                    id="batch-compare-mode"
                    className="select"
                    style={{ width: 'auto', minWidth: 230 }}
                    value={compareMode}
                    onChange={(e) => {
                      setCompareMode(e.target.value === 'hybrid' ? 'hybrid' : 'staged')
                      setParamsChanged(true)
                    }}
                  >
                    <option value="staged">三階段加速（ID → BM25 100% → 語意 100%）</option>
                    <option value="hybrid">單階段混合加權（語意 × BM25）</option>
                  </select>
                </div>
                {compareMode === 'hybrid' ? (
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
                      onChange={(e) => {
                        setSemanticWeight(Number(e.target.value))
                        setParamsChanged(true)
                      }}
                    />
                  </div>
                ) : (
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    保留原檔列順序 · 前兩階段跳過語意模型加速
                  </span>
                )}
              </div>

              <div className="row">
                <button
                  id="batch-run-btn"
                  type="button"
                  className="btn btn-primary"
                  disabled={submitting || jobRunning}
                  onClick={() => void handleRun()}
                >
                  {jobRunning ? '批次比對中...' : `執行批次比對（共 ${preview.total_rows} 列）`}
                </button>
                <button
                  id="batch-export-btn"
                  type="button"
                  className="btn"
                  disabled={submitting || jobRunning || exporting}
                  onClick={() => void handleExport()}
                >
                  {exporting
                    ? '產生報告中...'
                    : completedJobId && !paramsChanged
                      ? '立即匯出 Excel 報告'
                      : '比對並匯出 Excel 報告'}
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

          {result.compare_mode === 'staged' && (
            <div className="panel row" style={{ padding: '10px 16px', gap: 10 }}>
              <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-secondary)' }}>
                三階段命中分布（保留原檔順序）：
              </span>
              <span className="badge badge-success">
                步驟1 ID 100%：{result.stage1_id_matches ?? 0} 筆
              </span>
              <span className="badge badge-success">
                步驟2 BM25 100%：{result.stage2_bm25_matches ?? 0} 筆
              </span>
              <span className="badge badge-primary">
                步驟3 語意 100%：{result.stage3_semantic_matches ?? 0} 筆
              </span>
            </div>
          )}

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
                High ≥80%（{counts.high}）
              </button>
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'medium' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('medium')}
              >
                Medium 75–80%（{counts.medium}）
              </button>
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'low' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('low')}
              >
                Low &lt;75%（{counts.low}）
              </button>
              <button
                type="button"
                className={`pill-btn ${confidenceFilter === 'spec_diff' ? 'active' : ''}`}
                onClick={() => setConfidenceFilter('spec_diff')}
              >
                ⚠ 數值/訊號不同（{counts.specDiff}）
              </button>
            </div>
            <input
              className="input"
              style={{ maxWidth: 280 }}
              placeholder="篩選 ID、內文、分類或差異數值/訊號..."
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
                  <th>Match Level</th>
                  <th>數值 / 訊號差異</th>
                  <th>Top-1 分數</th>
                  <th>推薦分類</th>
                  <th>Q&amp;A</th>
                </tr>
              </thead>
              <tbody>
                {filteredRows.length === 0 ? (
                  <tr>
                    <td colSpan={8} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                      沒有符合篩選條件的列
                    </td>
                  </tr>
                ) : (
                  filteredRows.map((row) => {
                    const top = row.matches[0]
                    const score = top?.score ?? 0
                    const level = getMatchLevel(top)
                    const isSelected = activeRow?.row_number === row.row_number
                    const levelBadge =
                      level === 'None' ? (
                        <span className="badge">無</span>
                      ) : level === 'High' ? (
                        <span className="badge badge-success">High</span>
                      ) : level === 'Medium' ? (
                        <span className="badge badge-warning">Medium</span>
                      ) : (
                        <span className="badge">Low</span>
                      )
                    const diffCell = top?.has_spec_diff ? (
                      <span
                        className="badge badge-spec-diff"
                        title={top.spec_diff_summary || '數值規格不同'}
                      >
                        {top.spec_diff_summary || '⚠ 數值不同'}
                      </span>
                    ) : (
                      '—'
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
                        <td>{diffCell}</td>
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
