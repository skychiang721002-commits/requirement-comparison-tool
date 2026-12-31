import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { FilterOptionsResponse, RequirementItem } from '../types/api'

interface LibraryPageProps {
  filters: FilterOptionsResponse
  onDataChanged: () => void
}

export function LibraryPage({ filters, onDataChanged }: LibraryPageProps) {
  const [items, setItems] = useState<RequirementItem[]>([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [sourceProject, setSourceProject] = useState('')
  const [categorySa, setCategorySa] = useState('')
  const [selected, setSelected] = useState<RequirementItem | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [newOpen, setNewOpen] = useState(false)
  const [newProject, setNewProject] = useState('default')
  const [newId, setNewId] = useState('')
  const [newContent, setNewContent] = useState('')
  const [newZh, setNewZh] = useState('')
  const [newCat, setNewCat] = useState('')
  const [newSupport, setNewSupport] = useState('')
  const [newAsil, setNewAsil] = useState('not safety relevant')

  const [editing, setEditing] = useState(false)
  const [editSaving, setEditSaving] = useState(false)
  const [editContent, setEditContent] = useState('')
  const [editZh, setEditZh] = useState('')
  const [editCat, setEditCat] = useState('')
  const [editSupport, setEditSupport] = useState('')
  const [editObjectType, setEditObjectType] = useState('')
  const [editAsil, setEditAsil] = useState('')
  const [editCysec, setEditCysec] = useState('')
  const [editFeature, setEditFeature] = useState('')
  const [editTargetDoc, setEditTargetDoc] = useState('')

  const [qaQuestion, setQaQuestion] = useState('')
  const [qaAnswer, setQaAnswer] = useState('')
  const [qaNotes, setQaNotes] = useState('')

  const fetchList = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await api.listRequirements({
        limit: 100,
        search: search || undefined,
        source_project: sourceProject || undefined,
        category_sa: categorySa || undefined,
      })
      setItems(data.items)
      setTotal(data.total)
      if (selected) {
        const refreshed = data.items.find((i) => i.id === selected.id) || null
        setSelected(refreshed)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '無法讀取資料庫')
    } finally {
      setLoading(false)
    }
  }, [search, sourceProject, categorySa, selected?.id])

  useEffect(() => {
    void fetchList()
  }, [search, sourceProject, categorySa])

  function startEdit(item: RequirementItem) {
    setEditContent(item.content)
    setEditZh(item.content_zh || '')
    setEditCat(item.category_sa || '')
    setEditSupport(item.category_support || '')
    setEditObjectType(item.object_type || '')
    setEditAsil(item.asil || '')
    setEditCysec(item.cysec || '')
    setEditFeature(item.system_feature || '')
    setEditTargetDoc(item.target_doc || '')
    setEditing(true)
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!selected || !editContent.trim()) return
    setEditSaving(true)
    setError(null)
    try {
      const updated = await api.updateRequirement(selected.id, {
        content: editContent.trim(),
        content_zh: editZh.trim() || null,
        category_sa: editCat.trim() || null,
        category_support: editSupport.trim() || null,
        object_type: editObjectType.trim() || null,
        asil: editAsil.trim() || null,
        cysec: editCysec.trim() || null,
        system_feature: editFeature.trim() || null,
        target_doc: editTargetDoc.trim() || null,
      })
      setSelected(updated)
      setEditing(false)
      await fetchList()
      onDataChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新失敗')
    } finally {
      setEditSaving(false)
    }
  }

  async function handleCreateRequirement(e: React.FormEvent) {
    e.preventDefault()
    if (!newContent.trim()) return
    setError(null)
    try {
      const created = await api.createRequirement({
        source_project: newProject.trim() || 'default',
        customer_object_id: newId.trim() || null,
        content: newContent.trim(),
        content_zh: newZh.trim() || null,
        category_sa: newCat.trim() || null,
        category_support: newSupport.trim() || null,
        asil: newAsil.trim() || null,
      })
      setNewOpen(false)
      setNewId('')
      setNewContent('')
      setNewZh('')
      setNewCat('')
      setNewSupport('')
      setSelected(created)
      setEditing(false)
      await fetchList()
      onDataChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : '新增失敗')
    }
  }

  async function handleDeleteRequirement(reqId: number) {
    setError(null)
    try {
      await api.deleteRequirement(reqId)
      if (selected?.id === reqId) {
        setSelected(null)
        setEditing(false)
      }
      await fetchList()
      onDataChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : '刪除失敗')
    }
  }

  async function handleAddQA(e: React.FormEvent) {
    e.preventDefault()
    if (!selected || !qaQuestion.trim()) return
    setError(null)
    try {
      await api.addQA(selected.id, {
        question: qaQuestion.trim(),
        answer: qaAnswer.trim(),
        notes: qaNotes.trim() || undefined,
      })
      setQaQuestion('')
      setQaAnswer('')
      setQaNotes('')
      await fetchList()
      onDataChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : '新增問答失敗')
    }
  }

  async function handleDeleteQA(qaId: number) {
    if (!selected) return
    setError(null)
    try {
      await api.deleteQA(selected.id, qaId)
      await fetchList()
      onDataChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : '刪除問答失敗')
    }
  }

  return (
    <section className="stack">
      <div className="page-header">
        <div>
          <h2>歷史需求資料庫（{total} 筆）</h2>
          <p>檢視、篩選、編輯分類欄位並維護一對多 Q&amp;A 問答紀錄。</p>
        </div>
        <button
          id="toggle-new-req-btn"
          type="button"
          className="btn btn-primary"
          onClick={() => setNewOpen((prev) => !prev)}
        >
          {newOpen ? '取消新增' : '＋ 新增歷史需求'}
        </button>
      </div>

      {newOpen && (
        <form className="panel stack" onSubmit={handleCreateRequirement}>
          <div className="grid-3">
            <div className="field">
              <label>案別（source_project）</label>
              <input
                className="input"
                value={newProject}
                onChange={(e) => setNewProject(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <label>需求 ID（A_CustomerObjectID）</label>
              <input
                className="input"
                value={newId}
                onChange={(e) => setNewId(e.target.value)}
              />
            </div>
            <div className="field">
              <label>分類（A_Category_SA）</label>
              <input
                className="input"
                placeholder="例如 SW / HW / ME / EE / OM / TE"
                value={newCat}
                onChange={(e) => setNewCat(e.target.value)}
              />
            </div>
          </div>
          <div className="grid-2">
            <div className="field">
              <label>支援分類（A_CategorySupport）</label>
              <input
                className="input"
                value={newSupport}
                onChange={(e) => setNewSupport(e.target.value)}
              />
            </div>
            <div className="field">
              <label>ASIL</label>
              <input
                className="input"
                value={newAsil}
                onChange={(e) => setNewAsil(e.target.value)}
              />
            </div>
          </div>
          <div className="field">
            <label>需求內文（必填）</label>
            <textarea
              className="textarea"
              style={{ minHeight: 90 }}
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label>中文翻譯 / 摘要（選填）</label>
            <input
              className="input"
              value={newZh}
              onChange={(e) => setNewZh(e.target.value)}
            />
          </div>
          <div className="row">
            <button type="submit" className="btn btn-primary">
              儲存需求
            </button>
          </div>
        </form>
      )}

      <div className="panel row">
        <input
          id="library-search"
          className="input"
          style={{ flex: 1, minWidth: 220 }}
          placeholder="搜尋內文、中文、ID 或 SystemFeature..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          className="select"
          style={{ width: 180 }}
          value={sourceProject}
          onChange={(e) => setSourceProject(e.target.value)}
        >
          <option value="">全部案別</option>
          {filters.source_projects.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <select
          className="select"
          style={{ width: 160 }}
          value={categorySa}
          onChange={(e) => setCategorySa(e.target.value)}
        >
          <option value="">全部分類</option>
          {filters.categories_sa.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div
        className="split-grid"
        style={{ gridTemplateColumns: 'minmax(0, 1.3fr) minmax(320px, 0.9fr)' }}
      >
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>案別</th>
                <th>ID</th>
                <th>需求內文</th>
                <th>分類</th>
                <th>Q&amp;A</th>
                <th>向量</th>
              </tr>
            </thead>
            <tbody>
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                    載入中...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                    尚無符合條件的歷史需求
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr
                    key={item.id}
                    className={`clickable ${selected?.id === item.id ? 'selected' : ''}`}
                    onClick={() => {
                      setSelected(item)
                      setEditing(false)
                    }}
                  >
                    <td>
                      <span className="badge badge-primary">{item.source_project}</span>
                    </td>
                    <td className="mono">
                      {item.customer_object_id || item.source_row_id || item.id}
                    </td>
                    <td>
                      <div className="truncate-cell">{item.content}</div>
                    </td>
                    <td>
                      {item.category_sa ? (
                        <span className="badge badge-success">{item.category_sa}</span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td>{item.qa_items.length}</td>
                    <td>
                      {item.has_embedding ? (
                        <span className="badge badge-success">已建</span>
                      ) : (
                        <span className="badge badge-warning">未建</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="panel stack">
          {!selected ? (
            <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '24px 8px' }}>
              請從左側列表點選一筆需求以檢視詳情、編輯分類與管理 Q&amp;A。
            </div>
          ) : (
            <>
              <div className="row-between">
                <div className="row" style={{ gap: 6 }}>
                  <span className="badge badge-primary">{selected.source_project}</span>
                  {(selected.customer_object_id || selected.source_row_id) && (
                    <span className="badge mono">
                      {selected.customer_object_id || selected.source_row_id}
                    </span>
                  )}
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <button
                    id="edit-req-btn"
                    type="button"
                    className="btn btn-sm"
                    onClick={() => (editing ? setEditing(false) : startEdit(selected))}
                  >
                    {editing ? '取消編輯' : '編輯分類'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-danger"
                    onClick={() => void handleDeleteRequirement(selected.id)}
                  >
                    刪除需求
                  </button>
                </div>
              </div>

              {selected.section_heading && (
                <div className="req-heading">章節：{selected.section_heading}</div>
              )}

              {editing ? (
                <form className="edit-box stack" onSubmit={handleSaveEdit}>
                  <div className="field">
                    <label>需求內文</label>
                    <textarea
                      className="textarea"
                      style={{ minHeight: 90 }}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                      required
                    />
                  </div>
                  <div className="field">
                    <label>中文翻譯 / 摘要</label>
                    <input
                      className="input"
                      value={editZh}
                      onChange={(e) => setEditZh(e.target.value)}
                    />
                  </div>
                  <div className="grid-2">
                    <div className="field">
                      <label>A_Category_SA</label>
                      <input
                        className="input"
                        value={editCat}
                        onChange={(e) => setEditCat(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>A_CategorySupport</label>
                      <input
                        className="input"
                        value={editSupport}
                        onChange={(e) => setEditSupport(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>A_ObjectType</label>
                      <input
                        className="input"
                        value={editObjectType}
                        onChange={(e) => setEditObjectType(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>A_ASIL</label>
                      <input
                        className="input"
                        value={editAsil}
                        onChange={(e) => setEditAsil(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>A_CySec</label>
                      <input
                        className="input"
                        value={editCysec}
                        onChange={(e) => setEditCysec(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>A_Target_Doc</label>
                      <input
                        className="input"
                        value={editTargetDoc}
                        onChange={(e) => setEditTargetDoc(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label>A_SystemFeature</label>
                    <input
                      className="input"
                      value={editFeature}
                      onChange={(e) => setEditFeature(e.target.value)}
                    />
                  </div>
                  <div className="row">
                    <button
                      type="submit"
                      className="btn btn-primary btn-sm"
                      disabled={editSaving}
                    >
                      {editSaving ? '儲存中...' : '儲存修改'}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <div className="req-content">{selected.content}</div>
                  {selected.content_zh && <div className="req-zh">{selected.content_zh}</div>}

                  <div className="row" style={{ gap: 6 }}>
                    {selected.category_sa && (
                      <span className="badge badge-success">{selected.category_sa}</span>
                    )}
                    {selected.category_support && (
                      <span className="badge">Support: {selected.category_support}</span>
                    )}
                    {selected.object_type && (
                      <span className="badge">{selected.object_type}</span>
                    )}
                    {selected.asil && <span className="badge">{selected.asil}</span>}
                    {selected.cysec && <span className="badge">CySec: {selected.cysec}</span>}
                    {selected.system_feature && (
                      <span className="badge">
                        Feature: {selected.system_feature.replace(/\n+/g, ' / ')}
                      </span>
                    )}
                    {selected.target_doc && (
                      <span className="badge">Doc: {selected.target_doc}</span>
                    )}
                    {selected.status && (
                      <span className="badge badge-primary">Status: {selected.status}</span>
                    )}
                    {selected.status_customer && (
                      <span className="badge">
                        客戶狀態: {selected.status_customer}
                      </span>
                    )}
                  </div>

                  {(selected.remark_internal ||
                    selected.object_text_bhtc ||
                    selected.remarks_for_customer ||
                    selected.remarks_from_customer) && (
                    <div
                      className="stack"
                      style={{
                        gap: 6,
                        marginTop: 8,
                        padding: '10px 12px',
                        background: 'var(--bg-subtle, #f8fafc)',
                        border: '1px solid var(--border-color, #e2e8f0)',
                        borderRadius: 8,
                        fontSize: 12.5,
                      }}
                    >
                      {selected.remark_internal && (
                        <div>
                          <strong>內部備註：</strong>
                          {selected.remark_internal}
                        </div>
                      )}
                      {selected.object_text_bhtc && (
                        <div>
                          <strong>BHTC 需求內文：</strong>
                          {selected.object_text_bhtc}
                        </div>
                      )}
                      {selected.remarks_for_customer && (
                        <div>
                          <strong>給客戶備註：</strong>
                          {selected.remarks_for_customer}
                        </div>
                      )}
                      {selected.remarks_from_customer && (
                        <div>
                          <strong>客戶回覆備註：</strong>
                          {selected.remarks_from_customer}
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}

              <div className="qa-section">
                <h4 style={{ fontSize: 13.5, marginBottom: 6 }}>
                  問答紀錄（{selected.qa_items.length}）
                </h4>
                {selected.qa_items.map((qa) => (
                  <div key={qa.id} className="qa-item">
                    <div className="row-between">
                      <div className="qa-q">Q：{qa.question}</div>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={() => void handleDeleteQA(qa.id)}
                      >
                        刪除
                      </button>
                    </div>
                    <div className="qa-a">A：{qa.answer || '（尚無回覆）'}</div>
                    {qa.notes && (
                      <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 4 }}>
                        備註：{qa.notes}
                      </div>
                    )}
                  </div>
                ))}

                <form className="stack" style={{ marginTop: 12 }} onSubmit={handleAddQA}>
                  <div className="field">
                    <label>新增提問（Question）</label>
                    <input
                      className="input"
                      placeholder="輸入當時向客戶確認的問題..."
                      value={qaQuestion}
                      onChange={(e) => setQaQuestion(e.target.value)}
                      required
                    />
                  </div>
                  <div className="field">
                    <label>回覆／結論（Answer）</label>
                    <textarea
                      className="textarea"
                      style={{ minHeight: 70 }}
                      placeholder="輸入客戶回覆或內部共識..."
                      value={qaAnswer}
                      onChange={(e) => setQaAnswer(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>備註（選填）</label>
                    <input
                      className="input"
                      value={qaNotes}
                      onChange={(e) => setQaNotes(e.target.value)}
                    />
                  </div>
                  <button type="submit" className="btn btn-primary btn-sm">
                    新增 Q&amp;A
                  </button>
                </form>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
