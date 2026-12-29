"""Initial schema for requirements, qa_items, requirement_embeddings, import_batches.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "requirements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_project", sa.String(length=120), nullable=False),
        sa.Column("source_row_id", sa.String(length=64), nullable=True),
        sa.Column("customer_object_id", sa.String(length=120), nullable=True),
        sa.Column("section_heading", sa.String(length=255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("normalized_content", sa.Text(), nullable=False),
        sa.Column("content_zh", sa.Text(), nullable=True),
        sa.Column("category_sa", sa.String(length=80), nullable=True),
        sa.Column("category_support", sa.String(length=120), nullable=True),
        sa.Column("object_type", sa.String(length=120), nullable=True),
        sa.Column("asil", sa.String(length=64), nullable=True),
        sa.Column("cysec", sa.String(length=64), nullable=True),
        sa.Column("system_feature", sa.Text(), nullable=True),
        sa.Column("target_doc", sa.String(length=255), nullable=True),
        sa.Column("extra_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_requirements_source_project", "requirements", ["source_project"])
    op.create_index("ix_requirements_customer_object_id", "requirements", ["customer_object_id"])
    op.create_index("ix_requirements_category_sa", "requirements", ["category_sa"])
    op.create_index("ix_requirements_object_type", "requirements", ["object_type"])
    op.create_index("ix_requirements_asil", "requirements", ["asil"])

    op.create_table(
        "qa_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("requirement_id", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("asked_by", sa.String(length=120), nullable=True),
        sa.Column("answered_by", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_qa_items_requirement_id", "qa_items", ["requirement_id"])

    op.create_table(
        "requirement_embeddings",
        sa.Column("requirement_id", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(length=200), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column("vector_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requirement_id"], ["requirements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("requirement_id"),
    )
    op.create_index(
        "ix_requirement_embeddings_model_name", "requirement_embeddings", ["model_name"]
    )

    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("source_project", sa.String(length=120), nullable=False),
        sa.Column("sheet_name", sa.String(length=120), nullable=True),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("imported_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("import_batches")
    op.drop_index("ix_requirement_embeddings_model_name", table_name="requirement_embeddings")
    op.drop_table("requirement_embeddings")
    op.drop_index("ix_qa_items_requirement_id", table_name="qa_items")
    op.drop_table("qa_items")
    op.drop_index("ix_requirements_asil", table_name="requirements")
    op.drop_index("ix_requirements_object_type", table_name="requirements")
    op.drop_index("ix_requirements_category_sa", table_name="requirements")
    op.drop_index("ix_requirements_customer_object_id", table_name="requirements")
    op.drop_index("ix_requirements_source_project", table_name="requirements")
    op.drop_table("requirements")
