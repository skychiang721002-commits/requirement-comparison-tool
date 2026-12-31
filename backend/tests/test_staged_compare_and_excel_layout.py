import io
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Requirement, RequirementEmbedding
from app.db.session import create_db_engine
from app.services.embedding.base import EmbeddingProvider
from app.services.excel_service import export_batch_compare_xlsx, run_batch_compare
from app.services.retrieval.vector import encode_vector
from app.services.text_normalizer import normalize_for_indexing


class _SpyEmbeddingProvider(EmbeddingProvider):
    provider_name = "spy"
    model_name = "spy-mock-16d"

    def __init__(self) -> None:
        self.queried_texts: list[str] = []

    @property
    def dimension(self) -> int:
        return 16

    def _vec(self, text: str) -> np.ndarray:
        rng = np.random.default_rng(abs(hash(text)) % (2**32))
        v = rng.random(16, dtype=np.float32)
        return v / np.linalg.norm(v)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]).astype(np.float32)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        self.queried_texts.extend(texts)
        return self.embed_documents(texts)


EXPECTED_HEADERS_28 = [
    "Excel Row",
    "Section Heading",
    "Customer Object ID",
    "Matched ID",
    "Customer Requirement",
    "Matched Content",
    "Matched Project",
    "Matched Terms",
    "Match Level",
    "Spec Diff Detail",
    "Top1 Score (%)",
    "Top1 Semantic (%)",
    "Top1 BM25 (%)",
    "Matched Chinese",
    "A_Category_SA",
    "A_CategorySupport",
    "A_ObjectType",
    "A_ASIL",
    "A_CySec",
    "A_SystemFeature",
    "A_Target_Doc",
    "Status",
    "A_Remark_Internal",
    "A_ObjectText_BHTC",
    "A_Remarks_for_Customer",
    "A_Status_Customer",
    "A_Remarks_from_Customer",
    "Reference Q&A",
]


def test_staged_compare_skips_embedding_preserves_order_and_exports_22_cols(tmp_path: Path) -> None:
    db_file = tmp_path / "staged.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    provider = _SpyEmbeddingProvider()

    with SessionMaker() as db:
        docs = [
            ("HIST-1", "Original wording for ID matched item."),
            ("HIST-2", "Touch panel shall support thin glove input cleanly."),
            ("HIST-3", "The central display shall operate up to +85°C continuously."),
            ("HIST-4", "Backlight brightness shall reach 800 cd/m2 across full area."),
        ]
        for obj_id, content in docs:
            norm = normalize_for_indexing(content)
            vec = provider.embed_documents([norm])[0]
            req = Requirement(
                source_project="SYN_HIST",
                customer_object_id=obj_id,
                content=content,
                normalized_content=norm,
                category_sa="HW",
            )
            req.embedding = RequirementEmbedding(
                model_name=provider.model_name,
                dimension=provider.dimension,
                vector_bytes=encode_vector(vec),
            )
            db.add(req)
        db.commit()

        incoming_csv = (
            "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
            # Row 2: Stage 1 exact ID match (wording differs)
            "HIST-1,Slightly rephrased requirement text for same ID.,Functional\n"
            # Row 3: Stage 2 exact normalized text match (different ID)
            "NEW-EXACT,Touch panel shall support thin glove input cleanly.,Functional\n"
            # Row 4: Must NOT match Stage 2 due to 105°C vs 85°C diff -> Stage 3
            "NEW-TEMP,The central display shall operate up to +105°C continuously.,Non Functional\n"
            # Row 5: Paraphrased -> Stage 3
            "NEW-PARA,Screen luminance should achieve eight hundred nits.,Non Functional\n"
            # Row 6: Stage 1 exact ID match again (verifies order NOT grouped by stage!)
            "hist-4,Different text but matching lowercase ID.,Non Functional\n"
        ).encode("utf-8")

        res = run_batch_compare(
            db=db,
            content=incoming_csv,
            filename="incoming.csv",
            provider=provider,
            default_semantic_weight=0.65,
            default_lexical_weight=0.35,
            top_k=2,
            compare_mode="staged",
        )

        # Strict original input order preserved
        assert [r.row_number for r in res.rows] == [2, 3, 4, 5, 6]
        assert res.compare_mode == "staged"
        assert res.stage1_id_matches == 2
        assert res.stage2_bm25_matches == 1
        assert res.stage3_semantic_matches == 2

        # Only Stage 3 queries should have triggered embedding inference!
        assert len(provider.queried_texts) == 2
        assert "105°C" in " ".join(provider.queried_texts)
        assert "luminance" in " ".join(provider.queried_texts)

        # Verify stage tags and scores
        assert res.rows[0].matches[0].match_stage == "id_exact"
        assert res.rows[0].matches[0].score == 1.0
        assert res.rows[1].matches[0].match_stage == "bm25_exact"
        assert res.rows[1].matches[0].score == 1.0
        assert res.rows[1].matches[0].lexical_score == 1.0
        assert res.rows[2].matches[0].match_stage == "semantic"
        assert res.rows[3].matches[0].match_stage == "semantic"
        assert res.rows[4].matches[0].match_stage == "id_exact"
        assert res.rows[4].matches[0].score == 1.0

        # Verify exported 22-column layout and Summary stage counts
        xlsx_bytes = export_batch_compare_xlsx(res)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        comp_ws = wb["Comparison_Results"]
        headers = [c.value for c in comp_ws[1]]
        assert headers == EXPECTED_HEADERS_28
        assert comp_ws.cell(row=2, column=3).value == "HIST-1"
        assert comp_ws.cell(row=2, column=4).value == "HIST-1"
        assert comp_ws.cell(row=2, column=9).value == "High"
        assert comp_ws.cell(row=3, column=9).value == "High"
        assert comp_ws.cell(row=6, column=9).value == "High"
        # Column I (Match Level) fill applied
        assert comp_ws.cell(row=2, column=9).fill.start_color.rgb.endswith("DCFCE7")
        # Every non-empty Match Level cell is strictly High, Medium, or Low
        for r_idx in range(2, comp_ws.max_row + 1):
            val = comp_ws.cell(row=r_idx, column=9).value
            if val is not None:
                assert val in {"High", "Medium", "Low"}

        summary_map = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True)}
        assert summary_map["Compare Mode"] == "staged"
        assert summary_map["Stage 1: ID Exact Matches"] == 2
        assert summary_map["Stage 2: BM25 100% Exact Matches"] == 1
        assert summary_map["Stage 3: Semantic Matches"] == 2

    engine.dispose()


def test_stage1_id_exact_reports_spec_diff_without_changing_high_level(tmp_path: Path) -> None:
    db_file = tmp_path / "stage1_diff.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    provider = _SpyEmbeddingProvider()

    with SessionMaker() as db:
        content = "Display luminance shall reach 800 cd/m2 across full active area."
        norm = normalize_for_indexing(content)
        vec = provider.embed_documents([norm])[0]
        req = Requirement(
            source_project="SYN_HIST",
            customer_object_id="HIST-LUM",
            content=content,
            normalized_content=norm,
            category_sa="HW",
        )
        req.embedding = RequirementEmbedding(
            model_name=provider.model_name,
            dimension=provider.dimension,
            vector_bytes=encode_vector(vec),
        )
        db.add(req)
        db.commit()

        incoming_csv = (
            "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
            "HIST-LUM,Display luminance shall reach 1000 cd/m2 across full active area.,HW\n"
        ).encode("utf-8")

        res = run_batch_compare(
            db=db,
            content=incoming_csv,
            filename="incoming.csv",
            provider=provider,
            default_semantic_weight=0.65,
            default_lexical_weight=0.35,
            top_k=1,
            compare_mode="staged",
        )
        top = res.rows[0].matches[0]
        assert top.match_stage == "id_exact"
        assert top.score == 1.0
        assert top.spec_penalty == 0.0
        assert top.has_spec_diff is True
        assert "1000" in (top.spec_diff_summary or "")
        assert "800" in (top.spec_diff_summary or "")

        xlsx_bytes = export_batch_compare_xlsx(res)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        comp_ws = wb["Comparison_Results"]
        assert comp_ws.cell(row=2, column=9).value == "High"
        assert "1000" in str(comp_ws.cell(row=2, column=10).value)
        assert comp_ws.cell(row=2, column=10).fill.start_color.rgb.endswith("FFEDD5")

    engine.dispose()


def test_import_and_export_six_extended_sa_fields_and_legacy_db_migration(tmp_path: Path) -> None:
    from sqlalchemy import inspect, text

    from app.db.session import ensure_schema_columns
    from app.services.excel_service import commit_sa_import, detect_column_mapping

    headers = [
        "ID",
        "A_CustomerObjectID",
        "Specification Analysis",
        "A_Target_Doc",
        "Status",
        "A_Remark_Internal",
        "A_ObjectText_BHTC",
        "A_Remarks_for_Customer",
        "A_Status_Customer",
        "A_Remarks_from_Customer",
    ]
    detected = detect_column_mapping(headers)
    assert detected["status"] == "Status"
    assert detected["remark_internal"] == "A_Remark_Internal"
    assert detected["object_text_bhtc"] == "A_ObjectText_BHTC"
    assert detected["remarks_for_customer"] == "A_Remarks_for_Customer"
    assert detected["status_customer"] == "A_Status_Customer"
    assert detected["remarks_from_customer"] == "A_Remarks_from_Customer"

    # Build a legacy SQLite schema WITHOUT the 6 new columns
    db_file = tmp_path / "legacy.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE requirements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_project VARCHAR(120) NOT NULL,
                    source_row_id VARCHAR(64),
                    customer_object_id VARCHAR(120),
                    section_heading VARCHAR(255),
                    content TEXT NOT NULL,
                    normalized_content TEXT NOT NULL,
                    content_zh TEXT,
                    category_sa VARCHAR(80),
                    category_support VARCHAR(120),
                    object_type VARCHAR(120),
                    asil VARCHAR(64),
                    cysec VARCHAR(64),
                    system_feature TEXT,
                    target_doc VARCHAR(255),
                    extra_metadata JSON NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO requirements (
                    source_project, customer_object_id, content, normalized_content,
                    target_doc, extra_metadata, created_at, updated_at
                ) VALUES (
                    'LEGACY_PRJ', 'SYN-LEG-1', 'Legacy display shall support dimming.',
                    'Legacy display shall support dimming.', 'HW Spec',
                    '{"Status": "Closed", "A_Remark_Internal": "Legacy note",
                      "A_ObjectText_BHTC": "Legacy BHTC text",
                      "A_Remarks_for_Customer": "Legacy reply",
                      "A_Status_Customer": "Accepted",
                      "A_Remarks_from_Customer": "Customer OK"}',
                    '2026-01-01 00:00:00', '2026-01-01 00:00:00'
                )
                """
            )
        )

    # Run idempotent schema upgrade (twice to verify safety)
    ensure_schema_columns(engine)
    ensure_schema_columns(engine)
    col_names = {c["name"] for c in inspect(engine).get_columns("requirements")}
    for expected_col in (
        "status",
        "remark_internal",
        "object_text_bhtc",
        "remarks_for_customer",
        "status_customer",
        "remarks_from_customer",
    ):
        assert expected_col in col_names

    # Create remaining tables (qa_items, embeddings, import_batches)
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    provider = _SpyEmbeddingProvider()

    with SessionMaker() as db:
        sa_csv = (
            "ID,A_CustomerObjectID,Specification Analysis,A_Target_Doc,Status,"
            "A_Remark_Internal,A_ObjectText_BHTC,A_Remarks_for_Customer,"
            "A_Status_Customer,A_Remarks_from_Customer\n"
            "SA1,SYN-EXT-1,New display shall support night mode.,SW Spec,Open,"
            "Check with EE,BHTC internal wording,Need confirmation,Pending,Will review\n"
        ).encode("utf-8")
        commit_sa_import(db, sa_csv, "sa_ext.csv", "EXT_PRJ", provider)

        inc_csv = (
            "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
            "SYN-EXT-1,New display shall support night mode.,Functional\n"
            "SYN-LEG-1,Legacy display shall support dimming.,Functional\n"
        ).encode("utf-8")
        res = run_batch_compare(
            db=db,
            content=inc_csv,
            filename="inc.csv",
            provider=provider,
            default_semantic_weight=0.65,
            default_lexical_weight=0.35,
            top_k=1,
            compare_mode="staged",
        )
        xlsx_bytes = export_batch_compare_xlsx(res)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb["Comparison_Results"]
        assert [c.value for c in ws[1]] == EXPECTED_HEADERS_28

        # Row 2: newly imported row (cols 22..27 = V..AA)
        assert ws.cell(row=2, column=22).value == "Open"
        assert ws.cell(row=2, column=23).value == "Check with EE"
        assert ws.cell(row=2, column=24).value == "BHTC internal wording"
        assert ws.cell(row=2, column=25).value == "Need confirmation"
        assert ws.cell(row=2, column=26).value == "Pending"
        assert ws.cell(row=2, column=27).value == "Will review"

        # Row 3: legacy row populated automatically via extra_metadata fallback
        assert ws.cell(row=3, column=22).value == "Closed"
        assert ws.cell(row=3, column=23).value == "Legacy note"
        assert ws.cell(row=3, column=24).value == "Legacy BHTC text"
        assert ws.cell(row=3, column=25).value == "Legacy reply"
        assert ws.cell(row=3, column=26).value == "Accepted"
        assert ws.cell(row=3, column=27).value == "Customer OK"

    engine.dispose()


def test_batch_compare_hybrid_mode_still_supported(test_client: TestClient) -> None:
    sa_csv = (
        "ID,A_CustomerObjectID,Specification Analysis,A_Category_SA,A_ObjectType\n"
        "SA1,SYN-H1,Display shall operate from 9V to 16V DC.,HW,Non Functional\n"
    ).encode("utf-8")
    test_client.post(
        "/api/v1/imports/commit",
        files={"file": ("sa.csv", sa_csv, "text/csv")},
        data={"source_project": "HYBRID_PRJ"},
    )
    inc_csv = (
        "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
        "SYN-H1,Display shall operate from 9V to 16V DC.,Non Functional\n"
    ).encode("utf-8")
    res = test_client.post(
        "/api/v1/compare/batch",
        files={"file": ("inc.csv", inc_csv, "text/csv")},
        data={"compare_mode": "hybrid", "top_k": "1"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["compare_mode"] == "hybrid"
    assert data["rows"][0]["matches"][0]["match_stage"] == "hybrid"
