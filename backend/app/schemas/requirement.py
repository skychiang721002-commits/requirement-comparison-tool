from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class QAItemBase(BaseModel):
    question: str = Field(..., min_length=1)
    answer: str = ""
    asked_by: str | None = None
    answered_by: str | None = None
    status: str = "closed"
    notes: str | None = None


class QAItemCreate(QAItemBase):
    pass


class QAItemUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=1)
    answer: str | None = None
    asked_by: str | None = None
    answered_by: str | None = None
    status: str | None = None
    notes: str | None = None


class QAItemOut(QAItemBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    requirement_id: int
    created_at: datetime
    updated_at: datetime


class RequirementBase(BaseModel):
    source_project: str = Field(default="default", min_length=1, max_length=120)
    source_row_id: str | None = Field(default=None, max_length=64)
    customer_object_id: str | None = Field(default=None, max_length=120)
    section_heading: str | None = Field(default=None, max_length=255)
    content: str = Field(..., min_length=1)
    content_zh: str | None = None
    category_sa: str | None = Field(default=None, max_length=80)
    category_support: str | None = Field(default=None, max_length=120)
    object_type: str | None = Field(default=None, max_length=120)
    asil: str | None = Field(default=None, max_length=64)
    cysec: str | None = Field(default=None, max_length=64)
    system_feature: str | None = None
    target_doc: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=120)
    remark_internal: str | None = None
    object_text_bhtc: str | None = None
    remarks_for_customer: str | None = None
    status_customer: str | None = Field(default=None, max_length=120)
    remarks_from_customer: str | None = None
    extra_metadata: dict[str, Any] = Field(default_factory=dict)


class RequirementCreate(RequirementBase):
    qa_items: list[QAItemCreate] = Field(default_factory=list)


class RequirementUpdate(BaseModel):
    source_project: str | None = Field(default=None, min_length=1, max_length=120)
    source_row_id: str | None = Field(default=None, max_length=64)
    customer_object_id: str | None = Field(default=None, max_length=120)
    section_heading: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, min_length=1)
    content_zh: str | None = None
    category_sa: str | None = Field(default=None, max_length=80)
    category_support: str | None = Field(default=None, max_length=120)
    object_type: str | None = Field(default=None, max_length=120)
    asil: str | None = Field(default=None, max_length=64)
    cysec: str | None = Field(default=None, max_length=64)
    system_feature: str | None = None
    target_doc: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=120)
    remark_internal: str | None = None
    object_text_bhtc: str | None = None
    remarks_for_customer: str | None = None
    status_customer: str | None = Field(default=None, max_length=120)
    remarks_from_customer: str | None = None
    extra_metadata: dict[str, Any] | None = None


class RequirementOut(RequirementBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    normalized_content: str
    has_embedding: bool = False
    embedding_model: str | None = None
    qa_items: list[QAItemOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class RequirementListResponse(BaseModel):
    items: list[RequirementOut]
    total: int
    skip: int
    limit: int


class FilterOptionsResponse(BaseModel):
    source_projects: list[str]
    categories_sa: list[str]
    object_types: list[str]
    asils: list[str]
