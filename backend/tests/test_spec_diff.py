import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.db.models import Requirement, RequirementEmbedding
from app.services.embedding.mock import HashEmbeddingProvider
from app.services.retrieval.hybrid import HybridRetriever
from app.services.retrieval.spec_diff import (
    analyze_spec_diff,
    apply_spec_diff_penalty,
    extract_spec_tokens,
)
from app.services.retrieval.vector import encode_vector
from app.services.text_normalizer import normalize_for_indexing


def _make_req(req_id: int, content: str, category: str, provider: HashEmbeddingProvider):
    norm = normalize_for_indexing(content)
    vec = provider.embed_documents([norm])[0]
    req = Requirement(
        id=req_id,
        source_project="SYN_PRJ",
        content=content,
        normalized_content=norm,
        category_sa=category,
    )
    req.embedding = RequirementEmbedding(
        requirement_id=req_id,
        model_name=provider.model_name,
        dimension=provider.dimension,
        vector_bytes=encode_vector(vec),
    )
    return req


def test_extract_spec_tokens_units_normalization_and_noise_filtering() -> None:
    text = (
        "Section 3.2 (Table 4, 1.2.3): Following UTE-80-811 and SYN-DISP-001, "
        'the 14.46" display (2560x1440, 16:9) shall operate from -40 to +85°C, '
        "9,5 V to 16.0 VDC, brightness 800 cd/m2, tolerance ±0.5 mm, ASIL B."
    )
    tokens = extract_spec_tokens(text)
    keys = {(t.category, t.canonical) for t in tokens}

    assert ("asil", "ASIL B") in keys
    assert ("resolution", "2560x1440") in keys
    assert ("ratio", "16:9") in keys
    assert ('unit:"', '14.46"') in keys
    assert ("unit:°C", "-40°C") in keys
    assert ("unit:°C", "85°C") in keys
    assert ("unit:V", "9.5V") in keys
    assert ("unit:V", "16V") in keys
    assert ("unit:cd/m²", "800cd/m²") in keys
    assert ("unit:mm", "±0.5mm") in keys

    # Noise like section/table/standard codes must not leak as bare numbers
    bare_nums = {t.canonical for t in tokens if t.category == "number"}
    assert "3.2" not in bare_nums
    assert "4" not in bare_nums
    assert "80" not in bare_nums
    assert "811" not in bare_nums
    assert "001" not in bare_nums


def test_analyze_spec_diff_detects_value_change_without_penalty() -> None:
    q = "The central display shall operate from -40°C to +105°C."
    d = "The central display shall operate from -40°C to +85°C."
    diff = analyze_spec_diff(q, d)
    assert diff.has_diff is True
    assert diff.penalty == 0.0
    assert diff.summary is not None
    assert "105°C" in diff.summary
    assert "85°C" in diff.summary
    # Spec diff no longer deducts similarity score or caps at 0.79
    assert apply_spec_diff_penalty(0.95, diff) == 0.95


def test_match_level_thresholds_80_75() -> None:
    from app.services.excel_service import _match_level

    assert _match_level(0.80)[0] == "High"
    assert _match_level(0.799)[0] == "Medium"
    assert _match_level(0.75)[0] == "Medium"
    assert _match_level(0.749)[0] == "Low"
    assert _match_level(None)[0] == "None"
    # Spec diff no longer overrides Match Level
    assert _match_level(0.95, has_spec_diff=True)[0] == "High"
    assert _match_level(0.77, has_spec_diff=True)[0] == "Medium"
    assert _match_level(0.60, has_spec_diff=True)[0] == "Low"
    # Exact stages map to High
    assert _match_level(1.0, match_stage="id_exact")[0] == "High"
    assert _match_level(1.0, match_stage="bm25_exact")[0] == "High"


def test_analyze_spec_diff_equivalent_units_and_partial_query() -> None:
    q_equiv = "Supply 9 V DC and luminance 800 nits."
    d_equiv = "Supply 9.0 VDC and luminance 800 cd/m2."
    assert analyze_spec_diff(q_equiv, d_equiv).has_diff is False
    assert apply_spec_diff_penalty(0.92, analyze_spec_diff(q_equiv, d_equiv)) == 0.92

    # Partial query without numbers should not trigger false diff
    q_short = "SMT8.2 rigidity test"
    d_full = "SMT8.2 front rigidity static load test 20 N"
    assert analyze_spec_diff(q_short, d_full).has_diff is False


def test_hybrid_retriever_prefers_exact_numeric_match_without_deducting_score() -> None:
    provider = HashEmbeddingProvider(dim=128)
    doc_85 = _make_req(
        1,
        "The central display shall operate from -40°C to +85°C continuously.",
        "HW",
        provider,
    )
    doc_105 = _make_req(
        2,
        "The central display shall operate from -40°C to +105°C continuously.",
        "HW",
        provider,
    )
    doc_other = _make_req(
        3,
        "Touch panel shall detect glove input without false trigger.",
        "EE",
        provider,
    )

    retriever = HybridRetriever(provider)

    # Case 1: Both 85°C and 105°C exist -> 105°C ranks #1 without diff, 85°C #2 with diff
    # and unpenalized score == raw_score
    results, _, _ = retriever.compare_batch(
        ["The central display shall operate from -40°C to +105°C continuously."],
        [doc_85, doc_105, doc_other],
        top_k=3,
    )
    assert results[0][0].requirement.id == 2
    assert results[0][0].has_spec_diff is False
    assert results[0][0].semantic_score == 1.0
    assert results[0][0].score > results[0][1].score

    assert results[0][1].requirement.id == 1
    assert results[0][1].has_spec_diff is True
    assert results[0][1].spec_penalty == 0.0
    assert results[0][1].score == results[0][1].raw_score

    # In Stage 3 (100% semantic), exact match still ranks #1 and mismatch is not penalized
    sem_results, _, _ = retriever.compare_batch(
        ["The central display shall operate from -40°C to +105°C continuously."],
        [doc_85, doc_105, doc_other],
        top_k=2,
        semantic_weight=1.0,
        lexical_weight=0.0,
    )
    assert sem_results[0][0].requirement.id == 2
    assert sem_results[0][0].has_spec_diff is False
    assert sem_results[0][0].score >= 0.80
    assert sem_results[0][1].requirement.id == 1
    assert sem_results[0][1].has_spec_diff is True
    assert sem_results[0][1].spec_penalty == 0.0
    assert sem_results[0][1].score == sem_results[0][1].raw_score

    # Case 2: Only 85°C exists -> still #1 with true score and spec diff summary populated
    only_old, _, _ = retriever.compare_batch(
        ["The central display shall operate from -40°C to +105°C continuously."],
        [doc_85, doc_other],
        top_k=2,
    )
    assert only_old[0][0].requirement.id == 1
    assert only_old[0][0].has_spec_diff is True
    assert only_old[0][0].spec_penalty == 0.0
    assert only_old[0][0].score == only_old[0][0].raw_score
    assert only_old[0][0].spec_diff_summary is not None
    assert "105°C" in only_old[0][0].spec_diff_summary
    assert "85°C" in only_old[0][0].spec_diff_summary


def test_api_and_excel_export_flag_spec_diff(test_client: TestClient) -> None:
    sa_csv = (
        "ID,A_CustomerObjectID,Specification Analysis,A_Category_SA,A_ObjectType\n"
        "SA1,SYN-T1,The display shall operate up to +85°C continuously.,HW,Non Functional\n"
        "SA2,SYN-T2,Touch panel shall support glove input.,SW,Functional\n"
    ).encode("utf-8")
    imp = test_client.post(
        "/api/v1/imports/commit",
        files={"file": ("sa.csv", sa_csv, "text/csv")},
        data={"source_project": "SPEC_DIFF_PRJ", "skip_headings": "true"},
    )
    assert imp.status_code == 200

    # Single compare API reports spec diff without deducting score
    cmp_res = test_client.post(
        "/api/v1/compare",
        json={
            "query": "The display shall operate up to +105°C continuously.",
            "top_k": 2,
            "min_score": 0.0,
        },
    )
    assert cmp_res.status_code == 200
    top = cmp_res.json()["matches"][0]
    assert top["requirement"]["customer_object_id"] == "SYN-T1"
    assert top["has_spec_diff"] is True
    assert top["spec_penalty"] == 0.0
    assert top["score"] == top["raw_score"]
    assert "105°C" in (top["spec_diff_summary"] or "")

    # Batch Excel export keeps Match Level in {High, Medium, Low} and flags Spec Diff Detail
    inc_csv = (
        "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
        "NEW-1,The display shall operate up to +105°C continuously.,Non Functional\n"
    ).encode("utf-8")
    exp = test_client.post(
        "/api/v1/compare/batch/export",
        files={"file": ("inc.csv", inc_csv, "text/csv")},
        data={"top_k": "2"},
    )
    assert exp.status_code == 200
    wb = load_workbook(io.BytesIO(exp.content))
    comp_ws = wb["Comparison_Results"]
    headers = [c.value for c in comp_ws[1]]
    level_idx = headers.index("Match Level") + 1
    detail_idx = headers.index("Spec Diff Detail") + 1
    assert comp_ws.cell(row=2, column=level_idx).value in {"High", "Medium", "Low"}
    assert "105°C" in str(comp_ws.cell(row=2, column=detail_idx).value)
    assert comp_ws.cell(row=2, column=detail_idx).fill.start_color.rgb.endswith("FFEDD5")

    summary_map = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True)}
    assert summary_map["Spec Diff Matches (Review)"] == 1
    total_levels = (
        summary_map["High Matches (>=80%)"]
        + summary_map["Medium Matches (75-79.9%)"]
        + summary_map["Low Matches (<75%)"]
    )
    assert total_levels == 1


def test_spec_diff_keeps_real_match_top1_over_unrelated_no_number_noise() -> None:
    import numpy as np

    from app.services.embedding.base import EmbeddingProvider

    class _ControlledProvider(EmbeddingProvider):
        provider_name = "controlled"
        model_name = "controlled-3d"

        def __init__(self, vectors: dict[str, list[float]]) -> None:
            self._vectors = vectors

        @property
        def dimension(self) -> int:
            return 3

        def embed_documents(self, texts: list[str]) -> np.ndarray:
            arr = np.array([self._vectors[t] for t in texts], dtype=np.float32)
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            return arr / norms

        def embed_queries(self, texts: list[str]) -> np.ndarray:
            return self.embed_documents(texts)

    query = "The resolution of the display is 2560x1440 px."
    res_text = "The resolution of the display is 1500x256 pixels."
    noise_text = "Generic display signal diagnostic interface description."
    exact_text = "The resolution of the display is 2560x1440 pixels."

    # Query vector = [1, 0, 0]
    # res_text cosine = 0.80, noise_text cosine = 0.56, exact_text cosine = 0.82
    vectors = {
        query: [1.0, 0.0, 0.0],
        res_text: [0.80, 0.60, 0.0],
        noise_text: [0.56, 0.0, 0.8285],
        exact_text: [0.82, 0.5724, 0.0],
    }
    provider = _ControlledProvider(vectors)

    def _req(req_id: int, text: str) -> Requirement:
        vec = provider.embed_documents([text])[0]
        req = Requirement(
            id=req_id,
            source_project="SYN_PRJ",
            content=text,
            normalized_content=text,
            category_sa="HW",
        )
        req.embedding = RequirementEmbedding(
            requirement_id=req_id,
            model_name=provider.model_name,
            dimension=3,
            vector_bytes=encode_vector(vec),
        )
        return req

    doc_res = _req(1, res_text)
    doc_noise = _req(2, noise_text)
    doc_exact = _req(3, exact_text)

    retriever = HybridRetriever(provider)

    # Without exact match: doc_res MUST stay #1 over unrelated 0.56 no-number doc_noise
    # and keep its unpenalized 0.80 score
    res_no_exact, _, _ = retriever.compare_batch(
        [query],
        [doc_res, doc_noise],
        top_k=2,
        semantic_weight=1.0,
        lexical_weight=0.0,
    )
    assert res_no_exact[0][0].requirement.id == 1
    assert res_no_exact[0][0].has_spec_diff is True
    assert res_no_exact[0][0].spec_penalty == 0.0
    assert res_no_exact[0][0].score == 0.8
    assert "2560x1440" in (res_no_exact[0][0].spec_diff_summary or "")
    assert "1500x256" in (res_no_exact[0][0].spec_diff_summary or "")

    # With exact match present: doc_exact wins #1 (0.82) and doc_res stays #2 (0.80 unpenalized)
    res_with_exact, _, _ = retriever.compare_batch(
        [query],
        [doc_res, doc_noise, doc_exact],
        top_k=3,
        semantic_weight=1.0,
        lexical_weight=0.0,
    )
    assert res_with_exact[0][0].requirement.id == 3
    assert res_with_exact[0][0].has_spec_diff is False
    assert res_with_exact[0][0].score >= 0.80
    assert res_with_exact[0][1].requirement.id == 1
    assert res_with_exact[0][1].has_spec_diff is True
    assert res_with_exact[0][1].spec_penalty == 0.0
    assert res_with_exact[0][1].score == 0.8
