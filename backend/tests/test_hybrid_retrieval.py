from app.db.models import Requirement, RequirementEmbedding
from app.services.embedding.mock import HashEmbeddingProvider
from app.services.retrieval.hybrid import HybridRetriever
from app.services.retrieval.vector import encode_vector
from app.services.text_normalizer import normalize_for_indexing


def _make_req(req_id: int, content: str, category: str, provider: HashEmbeddingProvider):
    norm = normalize_for_indexing(content)
    vec = provider.embed_documents([norm])[0]
    req = Requirement(
        id=req_id,
        source_project="demo",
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


def test_hybrid_retriever_empty_candidates() -> None:
    provider = HashEmbeddingProvider(dim=64)
    retriever = HybridRetriever(provider)
    results, w_sem, w_lex = retriever.compare_batch(["display resolution"], [])
    assert results == [[]]
    assert round(w_sem + w_lex, 2) == 1.0


def test_hybrid_retriever_ranks_relevant_requirement_first() -> None:
    provider = HashEmbeddingProvider(dim=128)
    candidates = [
        _make_req(
            1,
            "Capacitive touch performance with thin gloves using 10 mm conductive gauge.",
            "EE",
            provider,
        ),
        _make_req(
            2,
            "Electronic reliability prediction shall follow standard UTE-80-811.",
            "HW",
            provider,
        ),
        _make_req(
            3,
            "Backlight disables during reset and restores EEPROM within 2 seconds.",
            "SW",
            provider,
        ),
    ]
    retriever = HybridRetriever(provider, default_semantic_weight=0.65, default_lexical_weight=0.35)
    results, _, _ = retriever.compare_batch(
        ["PCBA reliability study according to UTE-80-811"],
        candidates,
        top_k=2,
    )
    assert len(results[0]) == 2
    assert results[0][0].requirement.id == 2
    assert results[0][0].score >= results[0][1].score
    assert "ute-80-811" in results[0][0].matched_terms


def test_hybrid_retriever_falls_back_to_bm25_when_no_embeddings() -> None:
    provider = HashEmbeddingProvider(dim=64)
    req = Requirement(
        id=1,
        source_project="demo",
        content="SMT8.2 front rigidity static load test 20 N",
        normalized_content="SMT8.2 front rigidity static load test 20 N",
        category_sa="ME",
    )
    retriever = HybridRetriever(provider)
    results, w_sem, w_lex = retriever.compare_batch(["SMT8.2 rigidity test"], [req], top_k=1)
    assert w_sem == 0.0
    assert w_lex == 1.0
    assert len(results[0]) == 1
    assert results[0][0].requirement.id == 1


def test_bm25_absolute_normalization_exact_vs_swapped_identifier() -> None:
    from app.services.retrieval.bm25 import BM25Scorer

    docs = [
        "If fault detected on link then ENABLE_DISPLAY = ACTIVATED and VIDEO_FAULT = DETECTED.",
        "If fault detected on link then ENABLE_DISPLAY = ACTIVATED and TACTILE_FAULT = DETECTED.",
        "Power supply operating voltage range shall be 9 V to 16 V DC.",
        "Mechanical front rigidity static load test shall withstand 20 N.",
        "Privacy shutter film integration must not alter backlight connector.",
    ]
    scorer = BM25Scorer(docs)

    # Exact match hits 1.0 (100%)
    exact_scores = scorer.score(docs[1])
    assert round(float(exact_scores[1]), 4) == 1.0

    # Swapped identifier (TACTILE_FAULT vs VIDEO_FAULT) ranks #1 among others but is NOT 100%
    swapped_query = (
        "If fault detected on link then ENABLE_DISPLAY = ACTIVATED and AUDIO_FAULT = DETECTED."
    )
    swapped_scores = scorer.score(swapped_query)
    assert swapped_scores[0] > swapped_scores[2]
    assert swapped_scores[1] > swapped_scores[2]
    assert float(swapped_scores[0]) < 0.90
    assert float(swapped_scores[1]) < 0.90


def test_bm25_short_query_vs_long_doc_and_single_doc_fallback() -> None:
    from app.services.retrieval.bm25 import BM25Scorer

    long_doc = (
        "Display backlight brightness luminance uniformity contrast ratio viewing angle "
        "operating temperature storage humidity vibration shock compliance specification."
    )
    scorer = BM25Scorer([long_doc, "Power voltage current protection circuit.", "CAN bus timing."])
    scores = scorer.score("backlight brightness")
    assert float(scores[0]) < 0.45

    single = BM25Scorer(["Touch panel glove detection with 10 mm gauge."])
    assert round(float(single.score("Touch panel glove detection with 10 mm gauge.")[0]), 4) == 1.0
    assert float(single.score("Touch panel")[0]) < 0.60
