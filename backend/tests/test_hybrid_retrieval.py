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
