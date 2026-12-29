import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type {
  ImportBatch,
  ImportCommitResponse,
  ImportPreviewResponse,
} from '../types/api'

interface ImportPageProps {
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
  { key: 'qa_question', label: 'Q&A 問題（QA_Question）' },
  { key: 'qa_answer', label: 'Q&A 回覆（QA_Answer）' },
]

export function ImportPage({ onImported }: ImportPageProps) {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null)
  const [sheetName, setSheetName] = useState('')
  const [sourceProject, setSourceProject] = useState('STL_SA_Baseline')
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [skipHeadings, setSkipHeadings] = useState(true)
  const [replaceProject, setReplaceProject] = useState(false)

  const [loading, setLoading] = useState(false)
  const [rebuilding, setRebuilding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [commitResult, setCommitResult] = useState<ImportCommitResponse | null>(null)
  const [rebuildMsg, setRebuildMsg] = useState<string | null>(null)
  const [batches, setBatches] = useState<ImportBatch[]>([])

  async function loadBatches() {
    try {
      setBatches(await api.listImportBatches())
    } catch {
      // ignore initial failure when backend is starting
    }
  }

  useEffect(() => {
    void loadBatches()
  }, [])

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

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const selected = e.target.files?.[0] || null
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
    setLoading(true)
    setError(null)
    setCommitResult(null)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('source_project', sourceProject.trim() || 'default')
      if (sheetName) form.append('sheet_name', sheetName)
      form.append('column_mapping', JSON.stringify(mapping))
      form.append('skip_headings', String(skipHeadings))
      form.append('replace_project', String(replaceProject))

      const res = await api.commitImport(form)
      setCommitResult(res)
      await loadBatches()
      onImported()
    } catch (err) {
      setError(err instanceof Error ? err.message : '匯入失敗')
    } finally {
      setLoading(false)
    }
  }

  async function handleRebuild() {
    setRebuilding(true)
    setError(null)
    setRebuildMsg(null)
    try {
      const res = await api.rebuildIndex()
      setRebuildMsg(
        `已完成重建：${res.rebuilt_count} 筆向量（模型 ${res.embedding_model}，${res.dimension} 維）。`,
      )
      onImported()
    } catch (err) {
      setError(err instanceof Error ? err.message : '重建向量失敗')
    } finally {
      setRebuilding(false)
    }
  }

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h2>匯入歷史 SA 資料庫</h2>
          <p>
            上傳已分類完成的案子 Excel / CSV（作為比對資料庫），系統會自動對應欄位並建立向量索引。
          </p>
        </div>
        <div className="row">
          <a href={api.templateUrl} className="btn">
            下載 Excel 範本
          </a>
          <button
            type="button"
            className="btn"
            disabled={rebuilding}
            onClick={() => void handleRebuild()}
          >
            {rebuilding ? '重建中...' : '重建全部向量索引'}
          </button>
        </div>
      </div>

      {rebuildMsg && <div className="alert alert-success">{rebuildMsg}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      <div className="panel stack">
        <div className="dropzone">
          <input
            id="import-file-input"
            type="file"
            accept=".xlsx,.xlsm,.csv"
            onChange={handleFileChange}
          />
          <p style={{ marginTop: 8, fontSize: 12.5, color: 'var(--text-muted)' }}>
            支援 `.xlsx`、`.xlsm`、`.csv`（可試用 `sample_data/historical_sa_sample.csv`）
          </p>
        </div>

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
                  略過 `Heading` 列（並作為後續需求章節標題）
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
                disabled={loading}
                onClick={() => void handleCommit()}
              >
                {loading ? '匯入與建立索引中...' : '確認匯入至資料庫'}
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
