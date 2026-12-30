from pydantic import BaseModel, Field

from app.schemas.requirement import RequirementOut


class CompareFilters(BaseModel):
    source_project: str | None = None
    category_sa: str | None = None
    object_type: str | None = None
    asil: str | None = None


class CompareRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    semantic_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    lexical_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    filters: CompareFilters = Field(default_factory=CompareFilters)


class MatchItem(BaseModel):
    rank: int
    score: float
    raw_score: float | None = None
    spec_penalty: float = 0.0
    has_spec_diff: bool = False
    spec_diff_summary: str | None = None
    query_only_specs: list[str] = Field(default_factory=list)
    doc_only_specs: list[str] = Field(default_factory=list)
    match_stage: str | None = None
    semantic_score: float
    lexical_score: float
    matched_terms: list[str] = Field(default_factory=list)
    requirement: RequirementOut


class CompareResponse(BaseModel):
    query: str
    normalized_query: str
    total_candidates: int
    semantic_weight: float
    lexical_weight: float
    embedding_provider: str
    embedding_model: str
    matches: list[MatchItem]


class BatchCompareRow(BaseModel):
    row_number: int
    customer_object_id: str | None = None
    object_type: str | None = None
    section_heading: str | None = None
    query: str
    matches: list[MatchItem]


class BatchCompareResponse(BaseModel):
    filename: str
    sheet_name: str
    total_rows: int
    compared_rows: int
    skipped_headings: int
    total_candidates: int
    semantic_weight: float
    lexical_weight: float
    compare_mode: str = "staged"
    stage1_id_matches: int = 0
    stage2_bm25_matches: int = 0
    stage3_semantic_matches: int = 0
    embedding_provider: str
    embedding_model: str
    rows: list[BatchCompareRow]
