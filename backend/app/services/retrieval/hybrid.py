from dataclasses import dataclass

import numpy as np

from app.db.models import Requirement
from app.services.embedding.base import EmbeddingProvider
from app.services.retrieval.bm25 import BM25Scorer
from app.services.retrieval.vector import cosine_similarities, decode_vector
from app.services.text_normalizer import find_matched_terms


@dataclass
class ScoredMatch:
    rank: int
    score: float
    semantic_score: float
    lexical_score: float
    matched_terms: list[str]
    requirement: Requirement


class HybridRetriever:
    """Combines dense embedding cosine similarity with BM25 lexical scoring."""

    def __init__(
        self,
        provider: EmbeddingProvider,
        default_semantic_weight: float = 0.65,
        default_lexical_weight: float = 0.35,
    ) -> None:
        self.provider = provider
        self.default_semantic_weight = default_semantic_weight
        self.default_lexical_weight = default_lexical_weight

    def _resolve_weights(
        self, semantic_weight: float | None, lexical_weight: float | None
    ) -> tuple[float, float]:
        w_sem = (
            self.default_semantic_weight if semantic_weight is None else max(0.0, semantic_weight)
        )
        w_lex = (
            self.default_lexical_weight if lexical_weight is None else max(0.0, lexical_weight)
        )
        total = w_sem + w_lex
        if total <= 0.0:
            return 0.65, 0.35
        return w_sem / total, w_lex / total

    def _build_doc_matrix(
        self, candidates: list[Requirement]
    ) -> tuple[np.ndarray | None, list[int]]:
        """Collect stored vectors matching the active model_name."""
        vectors: list[np.ndarray] = []
        indices: list[int] = []
        active_model = self.provider.model_name
        expected_dim: int | None = None

        for idx, req in enumerate(candidates):
            emb = req.embedding
            if emb is None or emb.model_name != active_model or not emb.vector_bytes:
                continue
            vec = decode_vector(emb.vector_bytes)
            if expected_dim is None:
                expected_dim = vec.shape[0]
            if vec.shape[0] != expected_dim:
                continue
            vectors.append(vec)
            indices.append(idx)

        if not vectors:
            return None, []
        return np.vstack(vectors).astype(np.float32), indices

    def compare_batch(
        self,
        queries: list[str],
        candidates: list[Requirement],
        top_k: int = 5,
        min_score: float = 0.0,
        semantic_weight: float | None = None,
        lexical_weight: float | None = None,
    ) -> tuple[list[list[ScoredMatch]], float, float]:
        w_sem, w_lex = self._resolve_weights(semantic_weight, lexical_weight)
        if not queries or not candidates:
            return [[] for _ in queries], w_sem, w_lex

        docs = [req.normalized_content or req.content for req in candidates]
        bm25 = BM25Scorer(docs)

        # Compute semantic matrix if any matching embeddings exist and semantic weight > 0
        doc_matrix, valid_indices = (
            self._build_doc_matrix(candidates) if w_sem > 0.0 else (None, [])
        )
        query_vecs: np.ndarray | None = None
        if doc_matrix is not None and valid_indices:
            query_vecs = self.provider.embed_queries(queries)
        elif w_sem > 0.0 and w_lex == 0.0:
            # No stored vectors for active model: avoid dividing by zero, rely on empty scores
            return [[] for _ in queries], w_sem, w_lex

        # If no embeddings match current model yet, gracefully fall back to BM25-only scoring
        effective_w_sem = w_sem if doc_matrix is not None else 0.0
        effective_w_lex = w_lex if doc_matrix is not None else 1.0

        all_results: list[list[ScoredMatch]] = []
        n_docs = len(candidates)

        for q_idx, query in enumerate(queries):
            lex_scores = bm25.score(query)
            sem_scores = np.zeros(n_docs, dtype=np.float32)

            if query_vecs is not None and doc_matrix is not None and valid_indices:
                sub_sims = cosine_similarities(query_vecs[q_idx], doc_matrix)
                for local_pos, doc_pos in enumerate(valid_indices):
                    sem_scores[doc_pos] = sub_sims[local_pos]

            combined = effective_w_sem * sem_scores + effective_w_lex * lex_scores
            order = np.argsort(-combined)

            matches: list[ScoredMatch] = []
            for doc_idx in order:
                score_val = float(combined[doc_idx])
                if score_val < min_score:
                    continue
                req = candidates[int(doc_idx)]
                terms = find_matched_terms(query, req.content)
                matches.append(
                    ScoredMatch(
                        rank=len(matches) + 1,
                        score=round(score_val, 4),
                        semantic_score=round(float(sem_scores[doc_idx]), 4),
                        lexical_score=round(float(lex_scores[doc_idx]), 4),
                        matched_terms=terms,
                        requirement=req,
                    )
                )
                if len(matches) >= top_k:
                    break
            all_results.append(matches)

        return all_results, round(effective_w_sem, 4), round(effective_w_lex, 4)
