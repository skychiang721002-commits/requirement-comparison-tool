export interface QAItem {
  id: number
  requirement_id: number
  question: string
  answer: string
  asked_by: string | null
  answered_by: string | null
  status: string
  notes: string | null
  created_at: string
  updated_at: string
}

export interface RequirementItem {
  id: number
  source_project: string
  source_row_id: string | null
  customer_object_id: string | null
  section_heading: string | null
  content: string
  normalized_content: string
  content_zh: string | null
  category_sa: string | null
  category_support: string | null
  object_type: string | null
  asil: string | null
  cysec: string | null
  system_feature: string | null
  target_doc: string | null
  status?: string | null
  remark_internal?: string | null
  object_text_bhtc?: string | null
  remarks_for_customer?: string | null
  status_customer?: string | null
  remarks_from_customer?: string | null
  extra_metadata: Record<string, string>
  has_embedding: boolean
  embedding_model: string | null
  qa_items: QAItem[]
  created_at: string
  updated_at: string
}

export interface RequirementListResponse {
  items: RequirementItem[]
  total: number
  skip: number
  limit: number
}

export interface FilterOptionsResponse {
  source_projects: string[]
  categories_sa: string[]
  object_types: string[]
  asils: string[]
}

export interface MatchItem {
  rank: number
  score: number
  raw_score?: number | null
  spec_penalty?: number
  has_spec_diff?: boolean
  spec_diff_summary?: string | null
  query_only_specs?: string[]
  doc_only_specs?: string[]
  match_stage?: string | null
  semantic_score: number
  lexical_score: number
  matched_terms: string[]
  requirement: RequirementItem
}

export interface CompareResponse {
  query: string
  normalized_query: string
  total_candidates: number
  semantic_weight: number
  lexical_weight: number
  embedding_provider: string
  embedding_model: string
  matches: MatchItem[]
}

export interface BatchCompareRow {
  row_number: number
  customer_object_id: string | null
  object_type: string | null
  section_heading: string | null
  query: string
  matches: MatchItem[]
}

export interface BatchCompareResponse {
  filename: string
  sheet_name: string
  total_rows: number
  compared_rows: number
  skipped_headings: number
  total_candidates: number
  semantic_weight: number
  lexical_weight: number
  compare_mode?: string
  stage1_id_matches?: number
  stage2_bm25_matches?: number
  stage3_semantic_matches?: number
  embedding_provider: string
  embedding_model: string
  rows: BatchCompareRow[]
}

export interface ImportPreviewResponse {
  filename: string
  sheets: string[]
  selected_sheet: string
  headers: string[]
  total_rows: number
  suggested_mapping: Record<string, string | null>
  preview_rows: Record<string, string>[]
}

export interface ImportCommitResponse {
  batch_id: number
  filename: string
  source_project: string
  sheet_name: string
  total_rows: number
  imported_count: number
  skipped_count: number
  qa_created_count: number
  embedded_count: number
  embedding_model: string
  warnings: string[]
}

export interface QAImportCommitResponse {
  filename: string
  sheet_name: string
  total_rows: number
  attached_count: number
  duplicate_skipped_count: number
  unmatched_count: number
  skipped_count: number
  unmatched_ids: string[]
}

export interface ImportBatch {
  id: number
  filename: string
  source_project: string
  sheet_name: string | null
  total_rows: number
  imported_count: number
  skipped_count: number
  created_at: string
}

export interface HealthResponse {
  status: string
  version: string
  database_backend: string
  requirement_count: number
  embedding_count: number
  qa_count: number
  embedding_provider: string
  embedding_model: string
  hybrid_semantic_weight: number
  hybrid_lexical_weight: number
  offline_mode?: boolean
  frontend_served?: boolean
}

export interface RebuildIndexResponse {
  rebuilt_count: number
  embedding_provider: string
  embedding_model: string
  dimension: number
}

export type JobType = 'import' | 'rebuild' | 'batch_compare'
export type JobState = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface JobStatusResponse {
  job_id: string
  job_type: JobType
  status: JobState
  title: string
  phase: string
  message: string
  processed: number
  total: number
  percent: number
  elapsed_sec: number
  eta_sec: number | null
  created_at: string
  updated_at: string
  can_export: boolean
  result: Record<string, unknown> | null
  error: string | null
}
