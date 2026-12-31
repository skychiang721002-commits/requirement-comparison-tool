from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_project: Mapped[str] = mapped_column(String(120), nullable=False, default="default")
    source_row_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    customer_object_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    section_heading: Mapped[str | None] = mapped_column(String(255), nullable=True)

    content: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_zh: Mapped[str | None] = mapped_column(Text, nullable=True)

    category_sa: Mapped[str | None] = mapped_column(String(80), nullable=True)
    category_support: Mapped[str | None] = mapped_column(String(120), nullable=True)
    object_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    asil: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cysec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    system_feature: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_doc: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str | None] = mapped_column(String(120), nullable=True)
    remark_internal: Mapped[str | None] = mapped_column(Text, nullable=True)
    object_text_bhtc: Mapped[str | None] = mapped_column(Text, nullable=True)
    remarks_for_customer: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_customer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    remarks_from_customer: Mapped[str | None] = mapped_column(Text, nullable=True)

    extra_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    qa_items: Mapped[list["QAItem"]] = relationship(
        "QAItem",
        back_populates="requirement",
        cascade="all, delete-orphan",
        order_by="QAItem.id",
    )
    embedding: Mapped["RequirementEmbedding | None"] = relationship(
        "RequirementEmbedding",
        back_populates="requirement",
        uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_requirements_source_project", "source_project"),
        Index("ix_requirements_customer_object_id", "customer_object_id"),
        Index("ix_requirements_category_sa", "category_sa"),
        Index("ix_requirements_object_type", "object_type"),
        Index("ix_requirements_asil", "asil"),
    )


class QAItem(Base):
    __tablename__ = "qa_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requirement_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    asked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    answered_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="closed")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    requirement: Mapped[Requirement] = relationship("Requirement", back_populates="qa_items")


class RequirementEmbedding(Base):
    __tablename__ = "requirement_embeddings"

    requirement_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True
    )
    model_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    vector_bytes: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    requirement: Mapped[Requirement] = relationship("Requirement", back_populates="embedding")


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_project: Mapped[str] = mapped_column(String(120), nullable=False)
    sheet_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
