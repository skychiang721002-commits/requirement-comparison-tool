import csv
import io
import json
import threading
from collections.abc import Callable
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import ImportBatch, QAItem, Requirement
from app.schemas.compare import (
    BatchCompareResponse,
    BatchCompareRow,
    CompareFilters,
    MatchItem,
)
from app.schemas.imports import (
    ImportCommitResponse,
    ImportPreviewResponse,
    QAImportCommitResponse,
)
from app.services.embedding.base import EmbeddingProvider
from app.services.requirement_service import (
    load_candidates,
    serialize_requirement,
    upsert_embedding_for_requirements,
)
from app.services.retrieval.hybrid import HybridRetriever
from app.services.text_normalizer import normalize_for_indexing

# Auto-detection aliases for both historical SA sheets and incoming customer requirement sheets.
COLUMN_ALIASES: dict[str, list[str]] = {
    "source_row_id": ["id", "sa_id", "row_id", "no"],
    "customer_object_id": [
        "a_customerobjectid",
        "customer_object_id",
        "customerid",
        "req_id",
        "requirement_id",
        "object_id",
    ],
    "content": [
        "specification analysis",
        "specification_analysis",
        "requirement",
        "requirement text",
        "content",
        "description",
        "object text",
    ],
    "content_zh": ["sa_chinese", "chinese", "content_zh", "translation", "中文"],
    "category_sa": ["a_category_sa", "category_sa", "category", "main category"],
    "category_support": ["a_categorysupport", "category_support", "support category"],
    "object_type": ["a_objecttype", "object_type", "objecttype", "type"],
    "asil": ["a_asil", "asil"],
    "cysec": ["a_cysec", "cysec", "cybersecurity"],
    "system_feature": ["a_systemfeature", "system_feature", "feature"],
    "target_doc": ["a_target_doc", "target_doc", "target document"],
    "qa_question": ["qa_question", "question", "q&a question", "qa question"],
    "qa_answer": ["qa_answer", "answer", "q&a answer", "qa answer"],
    "qa_notes": ["qa_notes", "qa note", "notes"],
}

DEFAULT_SA_TEMPLATE_HEADERS = [
    "ID",
    "A_CustomerObjectID",
    "Specification Analysis",
    "SA_Chinese",
    "A_Category_SA",
    "A_CategorySupport",
    "A_ObjectType",
    "A_ASIL",
    "A_CySec",
    "A_SystemFeature",
    "A_Target_Doc",
    "QA_Question",
    "QA_Answer",
]


def _cell_to_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _parse_tabular(
    content: bytes, filename: str, sheet_name: str | None = None
) -> tuple[list[str], str, list[str], list[dict[str, str]]]:
    lower = filename.lower()
    if lower.endswith(".csv"):
        text: str | None = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("Unable to decode CSV file encoding.")
        reader = csv.reader(io.StringIO(text))
        all_rows = list(reader)
        if not all_rows:
            return ["CSV"], "CSV", [], []
        headers = [_cell_to_str(h) or f"Column_{idx + 1}" for idx, h in enumerate(all_rows[0])]
        data_rows: list[dict[str, str]] = []
        for raw_row in all_rows[1:]:
            row_map = {
                headers[i]: _cell_to_str(raw_row[i]) if i < len(raw_row) else ""
                for i in range(len(headers))
            }
            if any(row_map.values()):
                data_rows.append(row_map)
        return ["CSV"], "CSV", headers, data_rows

    if lower.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
            if not sheets:
                raise ValueError("Workbook contains no sheets.")
            selected = sheet_name if sheet_name and sheet_name in sheets else sheets[0]
            ws = wb[selected]
            raw_rows = list(ws.iter_rows(values_only=True))
            if not raw_rows:
                return sheets, selected, [], []
            headers = [
                _cell_to_str(h) or f"Column_{idx + 1}" for idx, h in enumerate(raw_rows[0])
            ]
            data_rows = []
            for raw_row in raw_rows[1:]:
                row_map = {
                    headers[i]: _cell_to_str(raw_row[i]) if i < len(raw_row) else ""
                    for i in range(len(headers))
                }
                if any(row_map.values()):
                    data_rows.append(row_map)
            return sheets, selected, headers, data_rows
        finally:
            wb.close()

    raise ValueError("Unsupported file format. Please upload an .xlsx, .xlsm, or .csv file.")


def detect_column_mapping(headers: list[str]) -> dict[str, str | None]:
    normalized_headers = {h.strip().lower(): h for h in headers}
    mapping: dict[str, str | None] = {}
    for field, aliases in COLUMN_ALIASES.items():
        matched: str | None = None
        for alias in aliases:
            if alias in normalized_headers:
                matched = normalized_headers[alias]
                break
        mapping[field] = matched
    return mapping


def _is_heading_row(object_type: str | None) -> bool:
    return bool(object_type and object_type.strip().lower() == "heading")


def inspect_tabular_file(
    content: bytes, filename: str, sheet_name: str | None = None
) -> ImportPreviewResponse:
    sheets, selected, headers, rows = _parse_tabular(content, filename, sheet_name)
    return ImportPreviewResponse(
        filename=filename,
        sheets=sheets,
        selected_sheet=selected,
        headers=headers,
        total_rows=len(rows),
        suggested_mapping=detect_column_mapping(headers),
        preview_rows=rows[:10],
    )


def _get_mapped(row: dict[str, str], mapping: dict[str, str | None], field: str) -> str | None:
    col = mapping.get(field)
    if not col:
        return None
    val = row.get(col, "").strip()
    return val or None


def stage_sa_import_rows(
    db: Session,
    content: bytes,
    filename: str,
    source_project: str,
    sheet_name: str | None = None,
    column_mapping_json: str | None = None,
    skip_headings: bool = True,
    replace_project: bool = False,
) -> tuple[ImportBatch, list[int], int, list[str]]:
    _, selected, headers, rows = _parse_tabular(content, filename, sheet_name)
    auto_map = detect_column_mapping(headers)
    if column_mapping_json:
        user_map = json.loads(column_mapping_json)
        if not isinstance(user_map, dict):
            raise ValueError("column_mapping must be a JSON object.")
        mapping = {**auto_map, **{k: v for k, v in user_map.items() if k in COLUMN_ALIASES}}
    else:
        mapping = auto_map

    content_col = mapping.get("content")
    if not content_col or content_col not in headers:
        raise ValueError(
            "A valid 'content' column (e.g. 'Specification Analysis') must be mapped."
        )

    warnings: list[str] = []
    if replace_project:
        db.execute(delete(Requirement).where(Requirement.source_project == source_project))
        db.flush()

    mapped_cols = {col for col in mapping.values() if col}
    created_reqs: list[Requirement] = []
    skipped_count = 0
    qa_created_count = 0
    current_heading: str | None = None

    for row in rows:
        req_text = _get_mapped(row, mapping, "content")
        object_type = _get_mapped(row, mapping, "object_type")
        if not req_text:
            skipped_count += 1
            continue
        if skip_headings and _is_heading_row(object_type):
            current_heading = req_text[:255]
            skipped_count += 1
            continue

        extras = {k: v for k, v in row.items() if k not in mapped_cols and v != ""}
        req = Requirement(
            source_project=source_project,
            source_row_id=_get_mapped(row, mapping, "source_row_id"),
            customer_object_id=_get_mapped(row, mapping, "customer_object_id"),
            section_heading=current_heading,
            content=req_text,
            normalized_content=normalize_for_indexing(req_text),
            content_zh=_get_mapped(row, mapping, "content_zh"),
            category_sa=_get_mapped(row, mapping, "category_sa"),
            category_support=_get_mapped(row, mapping, "category_support"),
            object_type=object_type,
            asil=_get_mapped(row, mapping, "asil"),
            cysec=_get_mapped(row, mapping, "cysec"),
            system_feature=_get_mapped(row, mapping, "system_feature"),
            target_doc=_get_mapped(row, mapping, "target_doc"),
            extra_metadata=extras,
        )
        qa_q = _get_mapped(row, mapping, "qa_question")
        qa_a = _get_mapped(row, mapping, "qa_answer") or ""
        qa_n = _get_mapped(row, mapping, "qa_notes")
        if qa_q:
            req.qa_items.append(QAItem(question=qa_q, answer=qa_a, notes=qa_n))
            qa_created_count += 1

        db.add(req)
        created_reqs.append(req)

    db.flush()
    batch = ImportBatch(
        filename=filename,
        source_project=source_project,
        sheet_name=selected,
        total_rows=len(rows),
        imported_count=len(created_reqs),
        skipped_count=skipped_count,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch, [req.id for req in created_reqs], qa_created_count, warnings


def commit_sa_import(
    db: Session,
    content: bytes,
    filename: str,
    source_project: str,
    provider: EmbeddingProvider,
    sheet_name: str | None = None,
    column_mapping_json: str | None = None,
    skip_headings: bool = True,
    replace_project: bool = False,
) -> ImportCommitResponse:
    batch, created_req_ids, qa_created_count, warnings = stage_sa_import_rows(
        db=db,
        content=content,
        filename=filename,
        source_project=source_project,
        sheet_name=sheet_name,
        column_mapping_json=column_mapping_json,
        skip_headings=skip_headings,
        replace_project=replace_project,
    )

    embedded_count = 0
    embedding_model = provider.model_name
    if created_req_ids:
        reqs = list(
            db.scalars(
                select(Requirement)
                .where(Requirement.id.in_(created_req_ids))
                .order_by(Requirement.id)
            ).all()
        )
        try:
            embedded_count = upsert_embedding_for_requirements(db, reqs, provider)
            db.commit()
        except RuntimeError as exc:
            warnings.append(
                f"Requirements were imported without embeddings ({exc}). "
                "Run /api/v1/index/rebuild after installing embedding extras."
            )

    return ImportCommitResponse(
        batch_id=batch.id,
        filename=filename,
        source_project=source_project,
        sheet_name=batch.sheet_name or "",
        total_rows=batch.total_rows,
        imported_count=batch.imported_count,
        skipped_count=batch.skipped_count,
        qa_created_count=qa_created_count,
        embedded_count=embedded_count,
        embedding_model=embedding_model,
        warnings=warnings,
    )


def generate_sa_template_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "SA"

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    ws.append(DEFAULT_SA_TEMPLATE_HEADERS)
    for col_idx in range(1, len(DEFAULT_SA_TEMPLATE_HEADERS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    sample_rows = [
        [
            "SA0001",
            "",
            "1.1 Display Requirements",
            "1.1 顯示需求",
            "",
            "",
            "Heading",
            "",
            "",
            "",
            "",
            "",
            "",
        ],
        [
            "SA0002",
            "SYN-DISP-001(A)",
            "The central display shall operate from 9.0 V to 16.0 V DC and -40°C to +85°C.",
            "中央顯示器須於 9.0 V 至 16.0 V DC 及 -40°C 至 +85°C 正常運作。",
            "HW",
            "TE",
            "Non Functional Requirement, product relevant",
            "not safety relevant",
            "No",
            "Power Management",
            "HW Spec",
            "Is luminance derating allowed above +75°C?",
            "Yes, up to 20% backlight derating is permitted above +75°C.",
        ],
    ]
    for row in sample_rows:
        ws.append(row)

    ws.freeze_panes = "A2"
    widths = [10, 20, 48, 36, 14, 16, 28, 18, 10, 20, 16, 36, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def validate_batch_compare_file(
    content: bytes,
    filename: str,
    *,
    sheet_name: str | None = None,
    content_col: str | None = None,
    type_col: str | None = None,
    skip_headings: bool = True,
) -> int:
    """Validate uploaded batch compare sheet and return estimated comparable row count."""
    _, _, headers, rows = _parse_tabular(content, filename, sheet_name)
    auto_map = detect_column_mapping(headers)
    resolved_content = content_col or auto_map.get("content")
    if not resolved_content or resolved_content not in headers:
        raise ValueError(
            "Unable to locate requirement text column (e.g. 'Specification Analysis')."
        )
    resolved_type = type_col if type_col in headers else auto_map.get("object_type")
    count = 0
    for row in rows:
        text = row.get(resolved_content, "").strip()
        obj_type = row.get(resolved_type, "").strip() or None if resolved_type else None
        if not text:
            continue
        if skip_headings and _is_heading_row(obj_type):
            continue
        count += 1
    return count


def run_batch_compare(
    db: Session,
    content: bytes,
    filename: str,
    provider: EmbeddingProvider,
    default_semantic_weight: float,
    default_lexical_weight: float,
    *,
    sheet_name: str | None = None,
    content_col: str | None = None,
    id_col: str | None = None,
    type_col: str | None = None,
    skip_headings: bool = True,
    top_k: int = 3,
    min_score: float = 0.0,
    semantic_weight: float | None = None,
    lexical_weight: float | None = None,
    filters: CompareFilters | None = None,
    progress_callback: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> BatchCompareResponse:
    _, selected, headers, rows = _parse_tabular(content, filename, sheet_name)
    auto_map = detect_column_mapping(headers)

    resolved_content = content_col or auto_map.get("content")
    if not resolved_content or resolved_content not in headers:
        raise ValueError(
            "Unable to locate requirement text column (e.g. 'Specification Analysis')."
        )
    resolved_id = id_col if id_col in headers else auto_map.get("customer_object_id")
    resolved_type = type_col if type_col in headers else auto_map.get("object_type")

    target_rows: list[tuple[int, str | None, str | None, str | None, str]] = []
    skipped_headings = 0
    current_heading: str | None = None

    for idx, row in enumerate(rows, start=2):
        text = row.get(resolved_content, "").strip()
        obj_id = row.get(resolved_id, "").strip() or None if resolved_id else None
        obj_type = row.get(resolved_type, "").strip() or None if resolved_type else None
        if not text:
            continue
        if skip_headings and _is_heading_row(obj_type):
            current_heading = text[:255]
            skipped_headings += 1
            continue
        target_rows.append((idx, obj_id, obj_type, current_heading, text))

    candidates = load_candidates(db, filters)
    retriever = HybridRetriever(
        provider=provider,
        default_semantic_weight=default_semantic_weight,
        default_lexical_weight=default_lexical_weight,
    )
    queries = [item[4] for item in target_rows]
    batch_matches, eff_sem, eff_lex = retriever.compare_batch(
        queries=queries,
        candidates=candidates,
        top_k=top_k,
        min_score=min_score,
        semantic_weight=semantic_weight,
        lexical_weight=lexical_weight,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )

    result_rows: list[BatchCompareRow] = []
    for (row_num, obj_id, obj_type, heading, q_text), scored_list in zip(
        target_rows, batch_matches, strict=True
    ):
        matches = [
            MatchItem(
                rank=m.rank,
                score=m.score,
                raw_score=m.raw_score,
                spec_penalty=m.spec_penalty,
                has_spec_diff=m.has_spec_diff,
                spec_diff_summary=m.spec_diff_summary,
                query_only_specs=m.query_only_specs,
                doc_only_specs=m.doc_only_specs,
                semantic_score=m.semantic_score,
                lexical_score=m.lexical_score,
                matched_terms=m.matched_terms,
                requirement=serialize_requirement(m.requirement),
            )
            for m in scored_list
        ]
        result_rows.append(
            BatchCompareRow(
                row_number=row_num,
                customer_object_id=obj_id,
                object_type=obj_type,
                section_heading=heading,
                query=q_text,
                matches=matches,
            )
        )

    return BatchCompareResponse(
        filename=filename,
        sheet_name=selected,
        total_rows=len(rows),
        compared_rows=len(result_rows),
        skipped_headings=skipped_headings,
        total_candidates=len(candidates),
        semantic_weight=eff_sem,
        lexical_weight=eff_lex,
        embedding_provider=provider.provider_name,
        embedding_model=provider.model_name,
        rows=result_rows,
    )


def generate_qa_template_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "QA"

    headers = ["A_CustomerObjectID", "QA_Question", "QA_Answer", "QA_Notes"]
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    ws.append(
        [
            "SYN-DISP-001(A)",
            "Does 16:9 tolerance allow slight bezel cropping?",
            "No active pixel cropping is permitted.",
            "Confirmed with optical team.",
        ]
    )
    ws.append(
        [
            "SYN-DISP-003(B)",
            "What simulated finger probe diameter is required?",
            "Use a 10 mm conductive cylinder for glove detection.",
            "Ref: test spec rev 2.",
        ]
    )
    ws.freeze_panes = "A2"
    for idx, width in enumerate([24, 42, 46, 30], start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def commit_qa_import(
    db: Session,
    content: bytes,
    filename: str,
    *,
    sheet_name: str | None = None,
    id_col: str | None = None,
    question_col: str | None = None,
    answer_col: str | None = None,
    notes_col: str | None = None,
    source_project: str | None = None,
) -> QAImportCommitResponse:
    _, selected, headers, rows = _parse_tabular(content, filename, sheet_name)
    auto_map = detect_column_mapping(headers)

    resolved_id = (
        id_col
        if id_col and id_col in headers
        else (auto_map.get("customer_object_id") or auto_map.get("source_row_id"))
    )
    resolved_q = (
        question_col
        if question_col and question_col in headers
        else auto_map.get("qa_question")
    )
    resolved_a = (
        answer_col if answer_col and answer_col in headers else auto_map.get("qa_answer")
    )
    resolved_n = notes_col if notes_col and notes_col in headers else auto_map.get("qa_notes")

    if not resolved_id or resolved_id not in headers:
        raise ValueError(
            "A valid ID column (e.g. 'A_CustomerObjectID' or 'ID') must be present."
        )
    if not resolved_q or resolved_q not in headers:
        raise ValueError(
            "A valid question column (e.g. 'QA_Question' or 'Question') must be present."
        )

    stmt = select(Requirement).options(selectinload(Requirement.qa_items))
    if source_project:
        stmt = stmt.where(Requirement.source_project == source_project)
    reqs = list(db.scalars(stmt).all())

    by_key: dict[str, Requirement] = {}
    existing_pairs: dict[int, set[tuple[str, str]]] = {}
    for req in reqs:
        if req.customer_object_id:
            by_key[req.customer_object_id.strip().lower()] = req
        if req.source_row_id:
            by_key.setdefault(req.source_row_id.strip().lower(), req)
        existing_pairs[req.id] = {
            (qa.question.strip(), qa.answer.strip()) for qa in req.qa_items
        }

    attached = 0
    duplicates = 0
    unmatched = 0
    skipped = 0
    unmatched_ids: list[str] = []
    seen_unmatched: set[str] = set()

    for row in rows:
        raw_id = row.get(resolved_id, "").strip()
        q_text = row.get(resolved_q, "").strip()
        a_text = row.get(resolved_a, "").strip() if resolved_a else ""
        n_text = row.get(resolved_n, "").strip() or None if resolved_n else None

        if not raw_id or not q_text:
            skipped += 1
            continue

        req = by_key.get(raw_id.lower())
        if req is None:
            unmatched += 1
            if raw_id not in seen_unmatched and len(unmatched_ids) < 50:
                seen_unmatched.add(raw_id)
                unmatched_ids.append(raw_id)
            continue

        pair = (q_text, a_text)
        if pair in existing_pairs[req.id]:
            duplicates += 1
            continue

        db.add(
            QAItem(
                requirement_id=req.id,
                question=q_text,
                answer=a_text,
                notes=n_text,
            )
        )
        existing_pairs[req.id].add(pair)
        attached += 1

    db.commit()
    return QAImportCommitResponse(
        filename=filename,
        sheet_name=selected,
        total_rows=len(rows),
        attached_count=attached,
        duplicate_skipped_count=duplicates,
        unmatched_count=unmatched,
        skipped_count=skipped,
        unmatched_ids=unmatched_ids,
    )


def _match_level(score: float | None, has_spec_diff: bool = False) -> tuple[str, str, str]:
    if score is None:
        return "None", "F1F5F9", "475569"
    if has_spec_diff:
        return "Spec Diff", "FFEDD5", "C2410C"
    if score >= 0.65:
        return "High", "DCFCE7", "047857"
    if score >= 0.40:
        return "Medium", "FEF3C7", "B45309"
    return "Low", "F1F5F9", "475569"


def _format_qa_text(qa_items: list[Any]) -> str:
    if not qa_items:
        return ""
    return "\n\n".join(f"Q: {qa.question}\nA: {qa.answer}" for qa in qa_items)


def export_batch_compare_xlsx(result: BatchCompareResponse) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Comparison_Results"

    headers = [
        "Excel Row",
        "Customer Object ID",
        "Object Type",
        "Section Heading",
        "Customer Requirement",
        "Match Level",
        "Spec Diff Detail",
        "Top1 Score (%)",
        "Top1 Semantic (%)",
        "Top1 BM25 (%)",
        "Matched Project",
        "Matched ID",
        "Matched Content",
        "Matched Chinese",
        "A_Category_SA",
        "A_CategorySupport",
        "A_ObjectType",
        "A_ASIL",
        "A_CySec",
        "A_SystemFeature",
        "A_Target_Doc",
        "Matched Terms",
        "Reference Q&A",
        "Top2 Score (%)",
        "Top2 Category_SA",
        "Top2 ID",
        "Top3 Score (%)",
        "Top3 Category_SA",
        "Top3 ID",
    ]

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    wrap_top = Alignment(vertical="top", wrap_text=True)

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    high_count = 0
    spec_diff_count = 0
    medium_count = 0
    low_count = 0
    none_count = 0

    for row_idx, row in enumerate(result.rows, start=2):
        top = row.matches[0] if len(row.matches) > 0 else None
        top2 = row.matches[1] if len(row.matches) > 1 else None
        top3 = row.matches[2] if len(row.matches) > 2 else None
        req = top.requirement if top else None

        level_label, level_color, level_text_color = _match_level(
            top.score if top else None,
            has_spec_diff=bool(top and top.has_spec_diff),
        )
        if level_label == "High":
            high_count += 1
        elif level_label == "Spec Diff":
            spec_diff_count += 1
        elif level_label == "Medium":
            medium_count += 1
        elif level_label == "Low":
            low_count += 1
        else:
            none_count += 1

        ws.append(
            [
                row.row_number,
                row.customer_object_id or "",
                row.object_type or "",
                row.section_heading or "",
                row.query,
                level_label,
                (top.spec_diff_summary or "") if top and top.has_spec_diff else "",
                round(top.score * 100, 1) if top else "",
                round(top.semantic_score * 100, 1) if top else "",
                round(top.lexical_score * 100, 1) if top else "",
                req.source_project if req else "",
                (req.customer_object_id or req.source_row_id or "") if req else "",
                req.content if req else "",
                req.content_zh or "" if req else "",
                req.category_sa or "" if req else "",
                req.category_support or "" if req else "",
                req.object_type or "" if req else "",
                req.asil or "" if req else "",
                req.cysec or "" if req else "",
                req.system_feature or "" if req else "",
                req.target_doc or "" if req else "",
                ", ".join(top.matched_terms) if top else "",
                _format_qa_text(req.qa_items) if req else "",
                round(top2.score * 100, 1) if top2 else "",
                (top2.requirement.category_sa or "") if top2 else "",
                (top2.requirement.customer_object_id or top2.requirement.source_row_id or "")
                if top2
                else "",
                round(top3.score * 100, 1) if top3 else "",
                (top3.requirement.category_sa or "") if top3 else "",
                (top3.requirement.customer_object_id or top3.requirement.source_row_id or "")
                if top3
                else "",
            ]
        )

        level_cell = ws.cell(row=row_idx, column=6)
        level_cell.fill = PatternFill(
            start_color=level_color, end_color=level_color, fill_type="solid"
        )
        level_cell.font = Font(bold=True, color=level_text_color)

        for c_idx in range(1, len(headers) + 1):
            ws.cell(row=row_idx, column=c_idx).alignment = wrap_top

    ws.freeze_panes = "A2"
    col_widths = [
        10, 22, 16, 24, 44, 13, 30, 13, 14, 12, 16, 20, 44, 34, 14, 16, 24, 16, 10,
        20, 16, 22, 42, 13, 15, 20, 13, 15, 20,
    ]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Sheet 2: All Top-K matches expanded (one row per incoming row × candidate rank)
    topk_ws = wb.create_sheet("All_TopK_Matches")
    topk_headers = [
        "Excel Row",
        "Customer Object ID",
        "Customer Requirement",
        "Rank",
        "Score (%)",
        "Semantic (%)",
        "BM25 (%)",
        "Spec Diff",
        "Matched Project",
        "Matched ID",
        "A_Category_SA",
        "A_CategorySupport",
        "A_ASIL",
        "Matched Content",
        "Matched Chinese",
        "Matched Terms",
        "Reference Q&A",
    ]
    topk_ws.append(topk_headers)
    for col_idx in range(1, len(topk_headers) + 1):
        cell = topk_ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    topk_row_idx = 2
    for row in result.rows:
        for match in row.matches:
            m_req = match.requirement
            topk_ws.append(
                [
                    row.row_number,
                    row.customer_object_id or "",
                    row.query,
                    match.rank,
                    round(match.score * 100, 1),
                    round(match.semantic_score * 100, 1),
                    round(match.lexical_score * 100, 1),
                    (match.spec_diff_summary or "Spec Diff") if match.has_spec_diff else "",
                    m_req.source_project,
                    m_req.customer_object_id or m_req.source_row_id or "",
                    m_req.category_sa or "",
                    m_req.category_support or "",
                    m_req.asil or "",
                    m_req.content,
                    m_req.content_zh or "",
                    ", ".join(match.matched_terms),
                    _format_qa_text(m_req.qa_items),
                ]
            )
            for c_idx in range(1, len(topk_headers) + 1):
                topk_ws.cell(row=topk_row_idx, column=c_idx).alignment = wrap_top
            topk_row_idx += 1

    topk_ws.freeze_panes = "A2"
    topk_widths = [10, 22, 42, 7, 11, 12, 11, 28, 16, 20, 14, 16, 16, 44, 34, 22, 42]
    for i, w in enumerate(topk_widths, start=1):
        topk_ws.column_dimensions[get_column_letter(i)].width = w

    # Sheet 3: Summary & confidence distribution
    summary = wb.create_sheet("Summary")
    summary_rows = [
        ["Item", "Value"],
        ["Input File", result.filename],
        ["Sheet Name", result.sheet_name],
        ["Total Rows", result.total_rows],
        ["Compared Rows", result.compared_rows],
        ["Skipped Headings", result.skipped_headings],
        ["Historical Candidates", result.total_candidates],
        ["Embedding Provider", result.embedding_provider],
        ["Embedding Model", result.embedding_model],
        ["Semantic Weight", result.semantic_weight],
        ["BM25 Weight", result.lexical_weight],
        ["High Matches (>=65%)", high_count],
        ["Spec Diff Matches (Review)", spec_diff_count],
        ["Medium Matches (40-64.9%)", medium_count],
        ["Low Matches (<40%)", low_count],
        ["No Match", none_count],
    ]
    for s_row in summary_rows:
        summary.append(s_row)
    summary.column_dimensions["A"].width = 28
    summary.column_dimensions["B"].width = 48
    summary.cell(row=1, column=1).fill = header_fill
    summary.cell(row=1, column=1).font = header_font
    summary.cell(row=1, column=2).fill = header_fill
    summary.cell(row=1, column=2).font = header_font

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
