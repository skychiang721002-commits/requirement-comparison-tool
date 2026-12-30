from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ImportPreviewResponse(BaseModel):
    filename: str
    sheets: list[str]
    selected_sheet: str
    headers: list[str]
    total_rows: int
    suggested_mapping: dict[str, str | None]
    preview_rows: list[dict[str, Any]]


class ImportCommitResponse(BaseModel):
    batch_id: int
    filename: str
    source_project: str
    sheet_name: str
    total_rows: int
    imported_count: int
    skipped_count: int
    qa_created_count: int
    embedded_count: int
    embedding_model: str
    warnings: list[str] = Field(default_factory=list)


class QAImportCommitResponse(BaseModel):
    filename: str
    sheet_name: str
    total_rows: int
    attached_count: int
    duplicate_skipped_count: int
    unmatched_count: int
    skipped_count: int
    unmatched_ids: list[str] = Field(default_factory=list)


class ImportBatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    source_project: str
    sheet_name: str | None
    total_rows: int
    imported_count: int
    skipped_count: int
    created_at: datetime
