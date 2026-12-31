import threading
from collections.abc import Callable

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.db.models import QAItem, Requirement, RequirementEmbedding
from app.schemas.compare import CompareFilters
from app.schemas.requirement import (
    FilterOptionsResponse,
    QAItemCreate,
    QAItemUpdate,
    RequirementCreate,
    RequirementOut,
    RequirementUpdate,
)
from app.services.embedding.base import EmbeddingProvider
from app.services.retrieval.vector import encode_vector
from app.services.text_normalizer import normalize_for_indexing


def _resolve_extra_field(
    primary: str | None,
    extra: dict[str, object] | None,
    aliases: tuple[str, ...],
) -> str | None:
    if primary is not None and primary.strip() != "":
        return primary
    if not extra:
        return primary
    lower_map = {str(k).strip().lower(): v for k, v in extra.items()}
    for alias in aliases:
        val = lower_map.get(alias)
        if val is not None:
            text_val = str(val).strip()
            if text_val:
                return text_val
    return primary


def serialize_requirement(req: Requirement) -> RequirementOut:
    emb = req.embedding
    extra = req.extra_metadata or {}
    return RequirementOut(
        id=req.id,
        source_project=req.source_project,
        source_row_id=req.source_row_id,
        customer_object_id=req.customer_object_id,
        section_heading=req.section_heading,
        content=req.content,
        normalized_content=req.normalized_content,
        content_zh=req.content_zh,
        category_sa=req.category_sa,
        category_support=req.category_support,
        object_type=req.object_type,
        asil=req.asil,
        cysec=req.cysec,
        system_feature=req.system_feature,
        target_doc=req.target_doc,
        status=_resolve_extra_field(
            req.status, extra, ("status", "a_status", "sa_status", "a_status_sa")
        ),
        remark_internal=_resolve_extra_field(
            req.remark_internal,
            extra,
            ("a_remark_internal", "remark_internal", "a_remarks_internal", "remarks_internal"),
        ),
        object_text_bhtc=_resolve_extra_field(
            req.object_text_bhtc,
            extra,
            ("a_objecttext_bhtc", "objecttext_bhtc", "object_text_bhtc"),
        ),
        remarks_for_customer=_resolve_extra_field(
            req.remarks_for_customer,
            extra,
            (
                "a_remarks_for_customer",
                "remarks_for_customer",
                "a_remark_for_customer",
                "remark_for_customer",
            ),
        ),
        status_customer=_resolve_extra_field(
            req.status_customer,
            extra,
            ("a_status_customer", "status_customer", "customer_status"),
        ),
        remarks_from_customer=_resolve_extra_field(
            req.remarks_from_customer,
            extra,
            (
                "a_remarks_from_customer",
                "remarks_from_customer",
                "a_remark_from_customer",
                "remark_from_customer",
            ),
        ),
        extra_metadata=extra,
        has_embedding=emb is not None,
        embedding_model=emb.model_name if emb is not None else None,
        qa_items=req.qa_items,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _apply_filters(stmt: Select, filters: CompareFilters) -> Select:
    if filters.source_project:
        stmt = stmt.where(Requirement.source_project == filters.source_project)
    if filters.category_sa:
        stmt = stmt.where(Requirement.category_sa == filters.category_sa)
    if filters.object_type:
        stmt = stmt.where(Requirement.object_type == filters.object_type)
    if filters.asil:
        stmt = stmt.where(Requirement.asil == filters.asil)
    return stmt


def load_candidates(db: Session, filters: CompareFilters | None = None) -> list[Requirement]:
    stmt = select(Requirement).options(
        selectinload(Requirement.qa_items),
        selectinload(Requirement.embedding),
    )
    if filters is not None:
        stmt = _apply_filters(stmt, filters)
    stmt = stmt.order_by(Requirement.id)
    return list(db.scalars(stmt).all())


def list_requirements(
    db: Session,
    *,
    skip: int = 0,
    limit: int = 50,
    search: str | None = None,
    source_project: str | None = None,
    category_sa: str | None = None,
    object_type: str | None = None,
    asil: str | None = None,
) -> tuple[list[Requirement], int]:
    filters = CompareFilters(
        source_project=source_project,
        category_sa=category_sa,
        object_type=object_type,
        asil=asil,
    )
    base_stmt = _apply_filters(select(Requirement), filters)
    if search:
        pattern = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                Requirement.content.ilike(pattern),
                Requirement.content_zh.ilike(pattern),
                Requirement.customer_object_id.ilike(pattern),
                Requirement.source_row_id.ilike(pattern),
                Requirement.system_feature.ilike(pattern),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0)
    items_stmt = (
        base_stmt.options(
            selectinload(Requirement.qa_items),
            selectinload(Requirement.embedding),
        )
        .order_by(Requirement.id.desc())
        .offset(skip)
        .limit(limit)
    )
    items = list(db.scalars(items_stmt).all())
    return items, total


def get_requirement(db: Session, requirement_id: int) -> Requirement | None:
    stmt = (
        select(Requirement)
        .where(Requirement.id == requirement_id)
        .options(
            selectinload(Requirement.qa_items),
            selectinload(Requirement.embedding),
        )
    )
    return db.scalar(stmt)


def build_length_sorted_text_batches(
    texts: list[str],
    max_batch_size: int,
    max_batch_chars: int = 6000,
) -> list[list[str]]:
    """Deduplicate exact texts, sort by ascending length, and pack into bounded batches."""
    if not texts:
        return []
    eff_size = max(1, max_batch_size)
    unique_sorted = sorted(dict.fromkeys(texts), key=len)
    batches: list[list[str]] = []
    current: list[str] = []
    current_chars = 0
    for text in unique_sorted:
        text_len = len(text)
        if current and (len(current) >= eff_size or current_chars + text_len > max_batch_chars):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(text)
        current_chars += text_len
    if current:
        batches.append(current)
    return batches


def upsert_embedding_for_requirements(
    db: Session,
    requirements: list[Requirement],
    provider: EmbeddingProvider,
    batch_size: int | None = None,
    *,
    commit_per_batch: bool = False,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> int:
    if not requirements:
        return 0
    eff_batch_size = max(1, batch_size or get_settings().embedding_batch_size)
    total = len(requirements)
    groups: dict[str, list[Requirement]] = {}
    for req in requirements:
        text = req.normalized_content or req.content
        groups.setdefault(text, []).append(req)

    if progress_callback is not None:
        progress_callback(0, total, "正在載入本地模型...")
    _ = provider.dimension
    if progress_callback is not None:
        progress_callback(0, total, "模型已載入，開始計算向量索引...")

    batches = build_length_sorted_text_batches(list(groups.keys()), eff_batch_size)
    count = 0
    for chunk_texts in batches:
        if cancel_event is not None and cancel_event.is_set():
            break
        vectors = provider.embed_documents(chunk_texts)
        for text, vec in zip(chunk_texts, vectors, strict=True):
            encoded = encode_vector(vec)
            dim = int(vec.shape[0])
            for req in groups[text]:
                existing = db.get(RequirementEmbedding, req.id)
                if existing is None:
                    db.add(
                        RequirementEmbedding(
                            requirement_id=req.id,
                            model_name=provider.model_name,
                            dimension=dim,
                            vector_bytes=encoded,
                        )
                    )
                else:
                    existing.model_name = provider.model_name
                    existing.dimension = dim
                    existing.vector_bytes = encoded
                count += 1
        if commit_per_batch:
            db.commit()
        else:
            db.flush()
        if progress_callback is not None:
            progress_callback(count, total, f"正在計算向量索引（{count} / {total} 筆）")

    if not commit_per_batch:
        db.flush()
    return count


def create_requirement(
    db: Session, payload: RequirementCreate, provider: EmbeddingProvider | None = None
) -> Requirement:
    req = Requirement(
        source_project=payload.source_project,
        source_row_id=payload.source_row_id,
        customer_object_id=payload.customer_object_id,
        section_heading=payload.section_heading,
        content=payload.content,
        normalized_content=normalize_for_indexing(payload.content),
        content_zh=payload.content_zh,
        category_sa=payload.category_sa,
        category_support=payload.category_support,
        object_type=payload.object_type,
        asil=payload.asil,
        cysec=payload.cysec,
        system_feature=payload.system_feature,
        target_doc=payload.target_doc,
        status=payload.status,
        remark_internal=payload.remark_internal,
        object_text_bhtc=payload.object_text_bhtc,
        remarks_for_customer=payload.remarks_for_customer,
        status_customer=payload.status_customer,
        remarks_from_customer=payload.remarks_from_customer,
        extra_metadata=payload.extra_metadata,
    )
    for qa in payload.qa_items:
        req.qa_items.append(
            QAItem(
                question=qa.question,
                answer=qa.answer,
                asked_by=qa.asked_by,
                answered_by=qa.answered_by,
                status=qa.status,
                notes=qa.notes,
            )
        )
    db.add(req)
    db.flush()

    if provider is not None:
        upsert_embedding_for_requirements(db, [req], provider)

    db.commit()
    return get_requirement(db, req.id)  # type: ignore[return-value]


def update_requirement(
    db: Session,
    req: Requirement,
    payload: RequirementUpdate,
    provider: EmbeddingProvider | None = None,
) -> Requirement:
    data = payload.model_dump(exclude_unset=True)
    content_changed = False
    for key, value in data.items():
        setattr(req, key, value)
        if key == "content":
            req.normalized_content = normalize_for_indexing(value)
            content_changed = True

    db.flush()
    if content_changed and provider is not None:
        upsert_embedding_for_requirements(db, [req], provider)

    db.commit()
    return get_requirement(db, req.id)  # type: ignore[return-value]


def delete_requirement(db: Session, req: Requirement) -> None:
    db.delete(req)
    db.commit()


def add_qa_item(db: Session, requirement_id: int, payload: QAItemCreate) -> QAItem:
    item = QAItem(
        requirement_id=requirement_id,
        question=payload.question,
        answer=payload.answer,
        asked_by=payload.asked_by,
        answered_by=payload.answered_by,
        status=payload.status,
        notes=payload.notes,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def update_qa_item(db: Session, item: QAItem, payload: QAItemUpdate) -> QAItem:
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return item


def delete_qa_item(db: Session, item: QAItem) -> None:
    db.delete(item)
    db.commit()


def get_filter_options(db: Session) -> FilterOptionsResponse:
    def _distinct(col) -> list[str]:
        stmt = select(col).where(col.is_not(None), col != "").distinct().order_by(col)
        return [str(val) for val in db.scalars(stmt).all()]

    return FilterOptionsResponse(
        source_projects=_distinct(Requirement.source_project),
        categories_sa=_distinct(Requirement.category_sa),
        object_types=_distinct(Requirement.object_type),
        asils=_distinct(Requirement.asil),
    )


def count_requirements_for_rebuild(
    db: Session, model_name: str, *, missing_only: bool = False
) -> int:
    stmt = select(func.count(Requirement.id))
    if missing_only:
        stmt = stmt.outerjoin(
            RequirementEmbedding, RequirementEmbedding.requirement_id == Requirement.id
        ).where(
            or_(
                RequirementEmbedding.requirement_id.is_(None),
                RequirementEmbedding.model_name != model_name,
            )
        )
    return int(db.scalar(stmt) or 0)


def rebuild_all_embeddings(
    db: Session,
    provider: EmbeddingProvider,
    *,
    missing_only: bool = False,
    batch_size: int | None = None,
    commit_per_batch: bool = True,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> int:
    stmt = select(Requirement).order_by(Requirement.id)
    if missing_only:
        stmt = stmt.outerjoin(
            RequirementEmbedding, RequirementEmbedding.requirement_id == Requirement.id
        ).where(
            or_(
                RequirementEmbedding.requirement_id.is_(None),
                RequirementEmbedding.model_name != provider.model_name,
            )
        )
    reqs = list(db.scalars(stmt).all())
    if not reqs:
        return 0
    for req in reqs:
        if not req.normalized_content:
            req.normalized_content = normalize_for_indexing(req.content)
    db.flush()
    count = upsert_embedding_for_requirements(
        db,
        reqs,
        provider,
        batch_size=batch_size,
        commit_per_batch=commit_per_batch,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )
    if commit_per_batch:
        db.commit()
    return count
