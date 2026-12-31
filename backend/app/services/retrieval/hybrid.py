import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from app.core.config import get_settings
from app.core.exceptions import JobCancelledError
from app.db.models import Requirement
from app.services.embedding.base import EmbeddingProvider
from app.services.requirement_service import build_length_sorted_text_batches
from app.services.retrieval.bm25 import BM25Scorer
from app.services.retrieval.spec_diff import (
    analyze_spec_diff,
    apply_spec_diff_penalty,
    spec_diff_rank_score,
)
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
    raw_score: float | None = None
    spec_penalty: float = 0.0
    has_spec_diff: bool = False
    spec_diff_summary: str | None = None
    query_only_specs: list[str] = field(default_factory=list)
    doc_only_specs: list[str] = field(default_factory=list)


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
        *,
        batch_size: int | None = None,
        progress_callback: Callable[[int, int, str], None] | None = None,
        cancel_event: threading.Event | None = None,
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
        total_queries = len(queries)
        if doc_matrix is not None and valid_indices:
            eff_batch_size = max(1, batch_size or get_settings().embedding_batch_size)
            groups: dict[str, list[int]] = {}
            for idx, q in enumerate(queries):
                groups.setdefault(q, []).append(idx)

            if progress_callback is not None:
                progress_callback(0, total_queries, "正在載入本地模型...")
            _ = self.provider.dimension
            if progress_callback is not None:
                progress_callback(0, total_queries, "模型已載入，開始向量編碼...")

            batches = build_length_sorted_text_batches(list(groups.keys()), eff_batch_size)
            vec_by_query: dict[str, np.ndarray] = {}
            done_count = 0

            for chunk_queries in batches:
                if cancel_event is not None and cancel_event.is_set():
                    raise JobCancelledError("Batch compare cancelled by user.")
                chunk_vecs = self.provider.embed_queries(chunk_queries)
                for q_text, vec in zip(chunk_queries, chunk_vecs, strict=True):
                    vec_by_query[q_text] = vec
                    done_count += len(groups[q_text])
                if progress_callback is not None:
                    progress_callback(
                        done_count,
                        total_queries,
                        f"正在編碼客戶需求（{done_count} / {total_queries} 筆）",
                    )

            query_vecs = np.vstack([vec_by_query[q] for q in queries]).astype(np.float32)
        elif w_sem > 0.0 and w_lex == 0.0:
            # No stored vectors for active model: avoid dividing by zero, rely on empty scores
            return [[] for _ in queries], w_sem, w_lex

        # If no embeddings match current model yet, gracefully fall back to BM25-only scoring
        effective_w_sem = w_sem if doc_matrix is not None else 0.0
        effective_w_lex = w_lex if doc_matrix is not None else 1.0

        all_results: list[list[ScoredMatch]] = []
        n_docs = len(candidates)

        for q_idx, query in enumerate(queries):
            if q_idx % 50 == 0 and cancel_event is not None and cancel_event.is_set():
                raise JobCancelledError("Batch compare cancelled by user.")
            lex_scores = bm25.score(query)
            sem_scores = np.zeros(n_docs, dtype=np.float32)

            if query_vecs is not None and doc_matrix is not None and valid_indices:
                sub_sims = cosine_similarities(query_vecs[q_idx], doc_matrix)
                for local_pos, doc_pos in enumerate(valid_indices):
                    sem_scores[doc_pos] = sub_sims[local_pos]

            combined = effective_w_sem * sem_scores + effective_w_lex * lex_scores
            order = np.argsort(-combined)

            pool_size = min(n_docs, max(top_k * 4, 20))
            pool: list[tuple[float, float, float, int, object]] = []
            for doc_idx in order[:pool_size]:
                idx_int = int(doc_idx)
                raw_score = float(combined[idx_int])
                req = candidates[idx_int]
                diff = analyze_spec_diff(query, req.content)
                rank_score = spec_diff_rank_score(raw_score, diff)
                final_score = apply_spec_diff_penalty(raw_score, diff)
                if final_score < min_score:
                    continue
                pool.append((rank_score, final_score, raw_score, idx_int, diff))

            # Use light tie-break so exact-spec matches win without letting unrelated
            # no-number docs displace genuine Top-1 spec-diff matches.
            pool.sort(key=lambda item: (-item[0], -item[1], -item[2]))

            matches: list[ScoredMatch] = []
            for _rank_score, final_score, raw_score, idx_int, diff in pool[:top_k]:
                req = candidates[idx_int]
                terms = find_matched_terms(query, req.content)
                matches.append(
                    ScoredMatch(
                        rank=len(matches) + 1,
                        score=round(final_score, 4),
                        raw_score=round(raw_score, 4),
                        spec_penalty=diff.penalty,  # type: ignore[attr-defined]
                        has_spec_diff=diff.has_diff,  # type: ignore[attr-defined]
                        spec_diff_summary=diff.summary,  # type: ignore[attr-defined]
                        query_only_specs=diff.query_only,  # type: ignore[attr-defined]
                        doc_only_specs=diff.doc_only,  # type: ignore[attr-defined]
                        semantic_score=round(float(sem_scores[idx_int]), 4),
                        lexical_score=round(float(lex_scores[idx_int]), 4),
                        matched_terms=terms,
                        requirement=req,
                    )
                )
            all_results.append(matches)
            if (
                progress_callback is not None
                and doc_matrix is None
                and ((q_idx + 1) % 50 == 0 or q_idx + 1 == total_queries)
            ):
                progress_callback(
                    q_idx + 1,
                    total_queries,
                    f"正在進行 BM25 比對（{q_idx + 1} / {total_queries} 筆）",
                )

        return all_results, round(effective_w_sem, 4), round(effective_w_lex, 4)
