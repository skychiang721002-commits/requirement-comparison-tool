import { useCallback, useEffect, useState } from 'react'
import { api } from './api/client'
import { BatchComparePage } from './pages/BatchComparePage'
import { ComparePage } from './pages/ComparePage'
import { ImportPage } from './pages/ImportPage'
import { LibraryPage } from './pages/LibraryPage'
import type { FilterOptionsResponse, HealthResponse } from './types/api'

type TabKey = 'compare' | 'batch' | 'library' | 'import'

const EMPTY_FILTERS: FilterOptionsResponse = {
  source_projects: [],
  categories_sa: [],
  object_types: [],
  asils: [],
}

export function App() {
  const [tab, setTab] = useState<TabKey>('compare')
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [filters, setFilters] = useState<FilterOptionsResponse>(EMPTY_FILTERS)

  const refreshMeta = useCallback(async () => {
    try {
      const [h, f] = await Promise.all([api.health(), api.getFilters()])
      setHealth(h)
      setFilters(f)
    } catch {
      setHealth(null)
    }
  }, [])

  useEffect(() => {
    void refreshMeta()
  }, [refreshMeta])

  const defaultSemanticWeight = health?.hybrid_semantic_weight ?? 0.65

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark" aria-hidden="true">
              RC
            </div>
            <div>
              <h1 className="brand-title">需求比對工具</h1>
              <div className="brand-sub">Harrier-270M × BM25 混合檢索工作台</div>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="主要功能選單">
            <button
              id="tab-compare"
              type="button"
              className={`nav-tab ${tab === 'compare' ? 'active' : ''}`}
              onClick={() => setTab('compare')}
            >
              單筆比對
            </button>
            <button
              id="tab-batch"
              type="button"
              className={`nav-tab ${tab === 'batch' ? 'active' : ''}`}
              onClick={() => setTab('batch')}
            >
              批次 Excel 比對
            </button>
            <button
              id="tab-library"
              type="button"
              className={`nav-tab ${tab === 'library' ? 'active' : ''}`}
              onClick={() => setTab('library')}
            >
              需求資料庫
            </button>
            <button
              id="tab-import"
              type="button"
              className={`nav-tab ${tab === 'import' ? 'active' : ''}`}
              onClick={() => setTab('import')}
            >
              匯入 SA 資料庫
            </button>
          </nav>

          <div className="status-chip" title={health ? health.embedding_model : '後端未連線'}>
            <span className={`status-dot ${health ? '' : 'offline'}`} />
            {health ? (
              <span>
                {health.offline_mode && (
                  <span
                    className="badge badge-success"
                    style={{ marginRight: 6, padding: '1px 6px' }}
                  >
                    離線
                  </span>
                )}
                {health.requirement_count} 筆需求 · {health.qa_count} 則 Q&amp;A ·{' '}
                {health.embedding_count < health.requirement_count && (
                  <span
                    className="badge badge-warning"
                    style={{ marginRight: 6, padding: '1px 6px' }}
                  >
                    缺向量 {health.requirement_count - health.embedding_count}
                  </span>
                )}
                <span className="mono">{health.embedding_model.split('/').pop()}</span>
              </span>
            ) : (
              <span>後端未連線（:8000）</span>
            )}
          </div>
        </div>
      </header>

      <main className="main-container">
        <div style={{ display: tab === 'compare' ? 'block' : 'none' }}>
          <ComparePage filters={filters} defaultSemanticWeight={defaultSemanticWeight} />
        </div>
        <div style={{ display: tab === 'batch' ? 'block' : 'none' }}>
          <BatchComparePage filters={filters} defaultSemanticWeight={defaultSemanticWeight} />
        </div>
        {tab === 'library' && (
          <LibraryPage filters={filters} onDataChanged={() => void refreshMeta()} />
        )}
        <div style={{ display: tab === 'import' ? 'block' : 'none' }}>
          <ImportPage filters={filters} health={health} onImported={() => void refreshMeta()} />
        </div>
      </main>
    </div>
  )
}

export default App
