import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { FileDropzone } from '../components/FileDropzone'
import { JobProgressCard } from '../components/JobProgressCard'
import type {
  FilterOptionsResponse,
  HealthResponse,
  ImportBatch,
  ImportCommitResponse,
  ImportPreviewResponse,
  JobStatusResponse,
  QAImportCommitResponse,
  RebuildIndexResponse,
} from '../types/api'

interface ImportPageProps {
  filters: FilterOptionsResponse
  health: HealthResponse | null
  onImported: () => void
}

const MAPPING_FIELDS: Array<{ key: string; label: string; required?: boolean }> = [
  { key: 'content', label: '需求內文（Specification Analysis）', required: true },
  { key: 'source_row_id', label: '列編號（ID）' },
  { key: 'customer_object_id', label: '客戶需求 ID（A_CustomerObjectID）' },
  { key: 'content_zh', label: '中文參考（SA_Chinese）' },
  { key: 'category_sa', label: '主分類（A_Category_SA）' },
  { key: 'category_support', label: '支援分類（A_CategorySupport）' },
  { key: 'object_type', label: '物件類型（A_ObjectType）' },
  { key: 'asil', label: 'ASIL（A_ASIL）' },
  { key: 'cysec', label: 'CySec（A_CySec）' },
  { key: 'system_feature', label: '系統功能（A_SystemFeature）' },
  { key: 'target_doc', label: '目標文件（A_Target_Doc）' },
  { key: 'status', label: '狀態（Status）' },
  { key: 'remark_internal', label: '內部備註（A_Remark_Internal）' },
  { key: 'object_text_bhtc', label: 'BHTC 需求內文（A_ObjectText_BHTC）' },
  { key: 'remarks_for_customer', label: '給客戶備註（A_Remarks_for_Customer）' },
  { key: 'status_customer', label: '客戶狀態（A_Status_Customer）' },
  { key: 'remarks_from_customer', label: '客戶回覆備註（A_Remarks_from_Customer）' },
  { key: 'qa_question', label: 'Q&A 問題（QA_Question）' },
  { key: 'qa_answer', label: 'Q&A 回覆（QA_Answer）' },
]

function isJobActive(job: JobStatusResponse | null): boolean {
  return job !== null && (job.status === 'queued' || job.status === 'running')
}

export function ImportPage({ filters, health, onImported }: ImportPageProps) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [sheetName, setSheetName] = useState('')
  const [sourceProject, setSourceProject] = useState('STL_SA_Baseline')
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [skipHeadings, setSkipHeadings] = useState(true)
  const [replaceProject, setReplaceProject] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [activeJob, setActiveJob] = useState<JobStatusResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [commitResult, setCommitResult] = useState<ImportCommitResponse | null>(null)
  const [rebuildMsg, setRebuildMsg] = useState<string | null>(null)
  const [batches, setBatches] = useState<ImportBatch[]>([])

  const [qaFile, setQaFile] = useState<File | null>(null)
  const [qaProject, setQaProject] = useState('')
  const [qaLoading, setQaLoading] = useState(false)
  const [qaResult, setQaResult] = useState<QAImportCommitResponse | null>(null)
  const [qaError, setQaError] = useState<string | null>(null)

  const handledJobIdsRef = useRef<Set<string>>(new Set())
  const jobRunning = isJobActive(activeJob)
  const missingEmbeddings = health
    ? Math.max(0, health.requirement_count - health.embedding_count)
    : 0

  async function loadBatches() {
    try {
      setBatches(await api.listImportBatches())
    } catch {
      // ignore initial failure when backend is starting
    }
  }

  useEffect(() => {
    void loadBatches()
    // Reattach to any active import/rebuild job after a browser refresh.
    void api
      .listJobs()
      .then((jobs) => {
        const ongoing = jobs.find(
          (j) =>
            (j.job_type === 'import' || j.job_type === 'rebuild') &&
            (j.status === 'queued' || j.status === 'running'),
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
          await loadBatches()
          onImported()
          if (updated.status === 'failed') {
            setError(updated.error || updated.message || '背景任務執行失敗')
          } else if (updated.job_type === 'import' && updated.result) {
            setCommitResult(updated.result as unknown as ImportCommitResponse)
          } else if (updated.job_type === 'rebuild' && updated.result) {
            const res = updated.result as unknown as RebuildIndexResponse
            if (updated.status === 'cancelled') {
              setRebuildMsg(updated.message)
            } else {
              setRebuildMsg(
                `已完成重建：${res.rebuilt_count} 筆向量（模型 ${res.embedding_model}，${res.dimension} 維）。`,
              )
            }
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '查詢任務進度失敗')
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
  }, [activeJob, onImported])

  async function runPreview(targetFile: File, targetSheet?: string) {
    setError(null)
    setCommitResult(null)
    try {
      const data = await api.previewFile(targetFile, targetSheet)
      setPreview(data)
      setSheetName(data.selected_sheet)
      setMapping(data.suggested_mapping)
    } catch (err) {
      setError(err instanceof Error ? err.message : '預覽失敗')
    }
  }

  function handleFileSelect(selected: File | null) {
    setFile(selected)
    if (selected) {
      const stem = selected.name.replace(/\.(xlsx|xlsm|csv)$/i, '')
      setSourceProject(stem.slice(0, 60) || 'default')
      void runPreview(selected)
    } else {
      setPreview(null)
    }
  }

  async function handleCommit() {
    if (!file || !mapping.content) {
      setError('請先選擇檔案並指定「需求內文」欄位。')
      return
    }
    setSubmitting(true)
    setError(null)
    setCommitResult(null)
    setRebuildMsg(null)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('source_project', sourceProject.trim() || 'default')
      if (sheetName) form.append('sheet_name', sheetName)
      form.append('column_mapping', JSON.stringify(mapping))
      form.append('skip_headings', String(skipHeadings))
      form.append('replace_project', String(replaceProject))

      const job = await api.commitImportAsync(form)
      setActiveJob(job)
      await loadBatches()
      onImported()
    } catch (err) {
      setError(err instanceof Error ? err.message : '匯入失敗')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCommitQA() {
    if (!qaFile) {
      setQaError('請先選擇 Q&A Excel / CSV 檔案。')
      return
    }
    setQaLoading(true)
    setQaError(null)
    setQaResult(null)
    try {
      const form = new FormData()
      form.append('file', qaFile)
      if (qaProject) form.append('source_project', qaProject)
      const res = await api.commitQAImport(form)
      setQaResult(res)
      onImported()
    } catch (err) {
      setQaError(err instanceof Error ? err.message : 'Q&A 匯入失敗')
    } finally {
      setQaLoading(false)
    }
  }

  async function handleRebuild(missingOnly: boolean) {
    setSubmitting(true)
    setError(null)
    setRebuildMsg(null)
    setCommitResult(null)
    try {
      const job = await api.rebuildIndexAsync(missingOnly)
      setActiveJob(job)
    } catch (err) {
      setError(err instanceof Error ? err.message : '啟動重建向量任務失敗')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleCancelJob() {
    if (!activeJob) return
    setCancelling(true)
    try {
      const updated = await api.cancelJob(activeJob.job_id)
      setActiveJob(updated)
    } catch (err) {
      setError(err instanceof Error ? err.message : '中止任務失敗')
      setCancelling(false)
    }
  }

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h2>匯入歷史 SA 資料庫</h2>
          <p>
            上傳已分類完成的案子 Excel / CSV（作為比對資料庫），系統會先秒速寫入文字，再於背景建立向量並顯示即時進度。
          </p>
        </div>
        <div className="row">
          <a href={api.templateUrl} className="btn">
            下載 SA 範本
          </a>
          {missingEmbeddings > 0 && (
            <button
              id="rebuild-missing-btn"
              type="button"
              className="btn btn-primary"
              disabled={submitting || jobRunning}
              onClick={() => void handleRebuild(true)}
            >
              補算缺漏向量（{missingEmbeddings} 筆）
            </button>
          )}
          <button
            type="button"
            className="btn"
            disabled={submitting || jobRunning}
            onClick={() => void handleRebuild(false)}
          >
            {jobRunning && activeJob?.job_type === 'rebuild' ? '重建中...' : '重建全部向量索引'}
          </button>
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

      {rebuildMsg && <div className="alert alert-success">{rebuildMsg}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      <div className="panel stack">
        <FileDropzone
          id="import-file-input"
          file={file}
          hint="支援 .xlsx、.xlsm、.csv（可試用 sample_data/historical_sa_sample.csv）"
          onFileSelect={handleFileSelect}
        />

        {preview && (
          <>
            <div className="grid-3">
              <div className="field">
                <label htmlFor="import-project">案別名稱（source_project）</label>
                <input
                  id="import-project"
                  className="input"
                  value={sourceProject}
                  onChange={(e) => setSourceProject(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="import-sheet">工作表（Sheet）</label>
                <select
                  id="import-sheet"
                  className="select"
                  value={sheetName}
                  onChange={(e) => {
                    const next = e.target.value
                    setSheetName(next)
                    if (file) void runPreview(file, next)
                  }}
                >
                  {preview.sheets.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ justifyContent: 'flex-end' }}>
                <span className="badge badge-primary" style={{ alignSelf: 'flex-start' }}>
                  偵測到 {preview.total_rows} 列資料 · {preview.headers.length} 個欄位
                </span>
              </div>
            </div>

            <div className="grid-3">
              {MAPPING_FIELDS.map((field) => (
                <div key={field.key} className="field">
                  <label>
                    {field.label}
                    {field.required ? ' *' : ''}
                  </label>
                  <select
                    className="select"
                    value={mapping[field.key] || ''}
                    onChange={(e) =>
                      setMapping((prev) => ({
                        ...prev,
                        [field.key]: e.target.value || null,
                      }))
                    }
                  >
                    <option value="">（忽略）</option>
                    {preview.headers.map((h) => (
                      <option key={h} value={h}>
                        {h}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>

            <div className="row-between">
              <div className="row" style={{ gap: 18 }}>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={skipHeadings}
                    onChange={(e) => setSkipHeadings(e.target.checked)}
                  />
                  略過 Heading 列（並作為後續需求章節標題）
                </label>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={replaceProject}
                    onChange={(e) => setReplaceProject(e.target.checked)}
                  />
                  覆蓋同案別既有資料
                </label>
              </div>

              <button
                id="commit-import-btn"
                type="button"
                className="btn btn-primary"
                disabled={submitting || jobRunning}
                onClick={() => void handleCommit()}
              >
                {submitting
                  ? '啟動匯入任務中...'
                  : jobRunning
                    ? '背景向量計算中...'
                    : '確認匯入至資料庫'}
              </button>
            </div>
          </>
        )}

        {commitResult && (
          <div className="alert alert-success">
            已匯入 <strong>{commitResult.imported_count}</strong> 筆需求（案別：
            {commitResult.source_project}）、略過 {commitResult.skipped_count} 列、建立{' '}
            {commitResult.qa_created_count} 筆 Q&amp;A、產生 {commitResult.embedded_count} 筆向量（
            <span className="mono">{commitResult.embedding_model}</span>）。
            {commitResult.warnings.length > 0 && (
              <div style={{ marginTop: 6, color: 'var(--warning)' }}>
                提醒：{commitResult.warnings.join(' / ')}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="panel stack" id="qa-import-panel">
        <div className="row-between">
          <div>
            <h3 style={{ fontSize: 15 }}>補充匯入 Q&amp;A 問答紀錄（依 A_CustomerObjectID 自動關聯）</h3>
            <p style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 3 }}>
              可將另外整理的客戶問答表批次掛載回既有歷史需求（重複的問答會自動略過，可安心重跑）。
            </p>
          </div>
          <a href={api.qaTemplateUrl} className="btn btn-sm">
            下載 Q&amp;A 範本
          </a>
        </div>

        <FileDropzone
          id="qa-import-file-input"
          file={qaFile}
          hint="欄位需包含 A_CustomerObjectID（或 ID）與 QA_Question（選填 QA_Answer、QA_Notes）"
          onFileSelect={(f) => {
            setQaFile(f)
            setQaResult(null)
            setQaError(null)
          }}
        />

        <div className="row-between">
          <div className="field" style={{ minWidth: 220 }}>
            <label htmlFor="qa-source-project">限定比對案別（選填）</label>
            <select
              id="qa-source-project"
              className="select"
              value={qaProject}
              onChange={(e) => setQaProject(e.target.value)}
            >
              <option value="">全部案別</option>
              {filters.source_projects.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
          <button
            id="commit-qa-import-btn"
            type="button"
            className="btn btn-primary"
            disabled={qaLoading || !qaFile}
            onClick={() => void handleCommitQA()}
          >
            {qaLoading ? '關聯匯入中...' : '批次關聯 Q&A'}
          </button>
        </div>

        {qaError && <div className="alert alert-error">{qaError}</div>}
        {qaResult && (
          <div className="alert alert-success">
            已掛載 <strong>{qaResult.attached_count}</strong> 則新 Q&amp;A、略過重複{' '}
            {qaResult.duplicate_skipped_count} 則、未找到對應需求 {qaResult.unmatched_count} 列、
            空白略過 {qaResult.skipped_count} 列。
            {qaResult.unmatched_ids.length > 0 && (
              <div style={{ marginTop: 6, fontSize: 12 }}>
                未對應 ID（前 {qaResult.unmatched_ids.length} 筆）：
                <span className="mono">{qaResult.unmatched_ids.slice(0, 10).join(', ')}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {batches.length > 0 && (
        <div className="panel stack">
          <h3 style={{ fontSize: 15 }}>近期匯入紀錄</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>檔名</th>
                  <th>案別</th>
                  <th>工作表</th>
                  <th>匯入筆數</th>
                  <th>略過</th>
                  <th>時間</th>
                </tr>
              </thead>
              <tbody>
                {batches.map((b) => (
                  <tr key={b.id}>
                    <td className="mono">{b.id}</td>
                    <td>{b.filename}</td>
                    <td>
                      <span className="badge badge-primary">{b.source_project}</span>
                    </td>
                    <td>{b.sheet_name || '—'}</td>
                    <td className="mono">{b.imported_count}</td>
                    <td className="mono">{b.skipped_count}</td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 12 }}>
                      {new Date(b.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}
