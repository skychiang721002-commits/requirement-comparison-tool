import type {
  BatchCompareResponse,
  CompareResponse,
  FilterOptionsResponse,
  HealthResponse,
  ImportBatch,
  ImportCommitResponse,
  ImportPreviewResponse,
  JobStatusResponse,
  QAItem,
  QAImportCommitResponse,
  RebuildIndexResponse,
  RequirementItem,
  RequirementListResponse,
} from '../types/api'

const API_BASE = '/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init)
  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const data = await res.json()
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
      }
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail)
  }
  if (res.status === 204) {
    return undefined as T
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<HealthResponse>('/health'),

  rebuildIndex: (missingOnly = false) =>
    request<RebuildIndexResponse>(`/index/rebuild?missing_only=${missingOnly}`, { method: 'POST' }),

  rebuildIndexAsync: (missingOnly = false) =>
    request<JobStatusResponse>(`/index/rebuild-async?missing_only=${missingOnly}`, {
      method: 'POST',
    }),

  listJobs: () => request<JobStatusResponse[]>('/jobs'),

  getJob: (jobId: string) => request<JobStatusResponse>(`/jobs/${jobId}`),

  cancelJob: (jobId: string) =>
    request<JobStatusResponse>(`/jobs/${jobId}/cancel`, { method: 'POST' }),

  getFilters: () => request<FilterOptionsResponse>('/requirements/filters'),

  listRequirements: (params: {
    skip?: number
    limit?: number
    search?: string
    source_project?: string
    category_sa?: string
    object_type?: string
    asil?: string
  }) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v))
    })
    return request<RequirementListResponse>(`/requirements?${qs.toString()}`)
  },

  createRequirement: (payload: {
    source_project: string
    customer_object_id?: string | null
    content: string
    content_zh?: string | null
    category_sa?: string | null
    category_support?: string | null
    object_type?: string | null
    asil?: string | null
    cysec?: string | null
    system_feature?: string | null
    target_doc?: string | null
  }) =>
    request<RequirementItem>('/requirements', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateRequirement: (id: number, payload: Partial<RequirementItem>) =>
    request<RequirementItem>(`/requirements/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteRequirement: (id: number) =>
    request<void>(`/requirements/${id}`, { method: 'DELETE' }),

  addQA: (requirementId: number, payload: { question: string; answer: string; notes?: string }) =>
    request<QAItem>(`/requirements/${requirementId}/qa`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteQA: (requirementId: number, qaId: number) =>
    request<void>(`/requirements/${requirementId}/qa/${qaId}`, { method: 'DELETE' }),

  compareSingle: (payload: {
    query: string
    top_k: number
    min_score: number
    semantic_weight: number
    lexical_weight: number
    filters: {
      source_project?: string | null
      category_sa?: string | null
      object_type?: string | null
      asil?: string | null
    }
  }) =>
    request<CompareResponse>('/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  previewFile: (file: File, sheetName?: string) => {
    const form = new FormData()
    form.append('file', file)
    if (sheetName) form.append('sheet_name', sheetName)
    return request<ImportPreviewResponse>('/imports/preview', { method: 'POST', body: form })
  },

  commitImport: (form: FormData) =>
    request<ImportCommitResponse>('/imports/commit', { method: 'POST', body: form }),

  commitImportAsync: (form: FormData) =>
    request<JobStatusResponse>('/imports/commit-async', { method: 'POST', body: form }),

  listImportBatches: () => request<ImportBatch[]>('/imports/batches'),

  templateUrl: `${API_BASE}/imports/template`,

  qaTemplateUrl: `${API_BASE}/imports/qa-template`,

  commitQAImport: (form: FormData) =>
    request<QAImportCommitResponse>('/imports/qa', { method: 'POST', body: form }),

  compareBatch: (form: FormData) =>
    request<BatchCompareResponse>('/compare/batch', { method: 'POST', body: form }),

  compareBatchAsync: (form: FormData) =>
    request<JobStatusResponse>('/compare/batch-async', { method: 'POST', body: form }),

  exportJobExcel: async (jobId: string): Promise<{ blob: Blob; filename: string }> => {
    const res = await fetch(`${API_BASE}/jobs/${jobId}/export`)
    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const data = await res.json()
        if (data?.detail) detail = String(data.detail)
      } catch {
        // ignore
      }
      throw new Error(detail)
    }
    const disposition = res.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
    const filename = match ? decodeURIComponent(match[1]) : 'comparison_results.xlsx'
    return { blob: await res.blob(), filename }
  },

  exportBatchExcel: async (form: FormData): Promise<{ blob: Blob; filename: string }> => {
    const res = await fetch(`${API_BASE}/compare/batch/export`, { method: 'POST', body: form })
    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const data = await res.json()
        if (data?.detail) detail = String(data.detail)
      } catch {
        // ignore
      }
      throw new Error(detail)
    }
    const disposition = res.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
    const filename = match ? decodeURIComponent(match[1]) : 'comparison_results.xlsx'
    return { blob: await res.blob(), filename }
  },
}
