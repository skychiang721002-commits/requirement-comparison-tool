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


def test_analyze_spec_diff_detects_value_change_and_caps_penalty() -> None:
    q = "The central display shall operate from -40°C to +105°C."
    d = "The central display shall operate from -40°C to +85°C."
    diff = analyze_spec_diff(q, d)
    assert diff.has_diff is True
    assert diff.penalty >= 0.12
    assert diff.summary is not None
    assert "105°C" in diff.summary
    assert "85°C" in diff.summary
    assert apply_spec_diff_penalty(0.95, diff) == 0.64


def test_analyze_spec_diff_equivalent_units_and_partial_query() -> None:
    q_equiv = "Supply 9 V DC and luminance 800 nits."
    d_equiv = "Supply 9.0 VDC and luminance 800 cd/m2."
    assert analyze_spec_diff(q_equiv, d_equiv).has_diff is False
    assert apply_spec_diff_penalty(0.92, analyze_spec_diff(q_equiv, d_equiv)) == 0.92

    # Partial query without numbers should not trigger false diff
    q_short = "SMT8.2 rigidity test"
    d_full = "SMT8.2 front rigidity static load test 20 N"
    assert analyze_spec_diff(q_short, d_full).has_diff is False


def test_hybrid_retriever_prefers_exact_numeric_match_and_downgrades_mismatch() -> None:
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

    # Case 1: Both 85°C and 105°C exist -> 105°C must rank #1 without diff, 85°C #2 with diff
    results, _, _ = retriever.compare_batch(
        ["The central display shall operate from -40°C to +105°C continuously."],
        [doc_85, doc_105, doc_other],
        top_k=3,
    )
    assert results[0][0].requirement.id == 2
    assert results[0][0].has_spec_diff is False
    assert results[0][0].score >= 0.65

    assert results[0][1].requirement.id == 1
    assert results[0][1].has_spec_diff is True
    assert results[0][1].score <= 0.64

    # Case 2: Only 85°C exists -> still #1 for reference, but downgraded & flagged
    only_old, _, _ = retriever.compare_batch(
        ["The central display shall operate from -40°C to +105°C continuously."],
        [doc_85, doc_other],
        top_k=2,
    )
    assert only_old[0][0].requirement.id == 1
    assert only_old[0][0].has_spec_diff is True
    assert only_old[0][0].score <= 0.64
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

    # Single compare API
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
    assert top["score"] <= 0.64
    assert top["raw_score"] is not None and top["raw_score"] > top["score"]
    assert "105°C" in (top["spec_diff_summary"] or "")

    # Batch Excel export flags Spec Diff level + detail + summary count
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
    assert comp_ws.cell(row=2, column=level_idx).value == "Spec Diff"
    assert "105°C" in str(comp_ws.cell(row=2, column=detail_idx).value)

    summary_map = {r[0]: r[1] for r in wb["Summary"].iter_rows(values_only=True)}
    assert summary_map["Spec Diff Matches (Review)"] == 1
