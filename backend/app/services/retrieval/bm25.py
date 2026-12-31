import math
from collections import Counter

import numpy as np
from rank_bm25 import BM25Okapi

from app.services.text_normalizer import tokenize_for_bm25


class BM25Scorer:
    """BM25Okapi scorer with absolute Self-BM25 + symmetric token-multiset F1 scaling.

    Unlike relative ``score / max_score`` normalization (which always reports 100% for the
    top hit even when key identifiers differ), this maps scores onto an absolute 0..1 scale
    so 1.0 (100%) only occurs on a true token-level exact match.
    """

    def __init__(self, documents: list[str]) -> None:
        self._tokenized_docs: list[list[str]] = [tokenize_for_bm25(doc) for doc in documents]
        self._doc_lens = np.array(
            [len(tokens) for tokens in self._tokenized_docs], dtype=np.float32
        )
        self._postings: dict[str, list[tuple[int, int]]] = {}
        for doc_idx, tokens in enumerate(self._tokenized_docs):
            for tok, cnt in Counter(tokens).items():
                self._postings.setdefault(tok, []).append((doc_idx, cnt))

        self._has_tokens = any(self._tokenized_docs)
        self._bm25: BM25Okapi | None = None
        self._max_idf = 0.0
        if self._has_tokens:
            self._bm25 = BM25Okapi(self._tokenized_docs)
            self._max_idf = max((float(v) for v in self._bm25.idf.values()), default=0.0)

    def score(self, query: str) -> np.ndarray:
        n_docs = len(self._tokenized_docs)
        if n_docs == 0:
            return np.zeros(0, dtype=np.float32)

        q_tokens = tokenize_for_bm25(query)
        if not q_tokens or not self._has_tokens or self._bm25 is None:
            return np.zeros(n_docs, dtype=np.float32)

        q_len = len(q_tokens)
        q_counter = Counter(q_tokens)
        overlaps = np.zeros(n_docs, dtype=np.float32)
        for tok, q_cnt in q_counter.items():
            for doc_idx, d_cnt in self._postings.get(tok, ()):
                overlaps[doc_idx] += min(q_cnt, d_cnt)
        denom = q_len + self._doc_lens
        f1_multiset = np.where(denom > 0, (2.0 * overlaps) / denom, 0.0).astype(np.float32)

        raw_scores = np.asarray(self._bm25.get_scores(q_tokens), dtype=np.float32)
        # Clamp negative IDF artifacts on tiny corpora (1-2 docs)
        clamped = np.maximum(raw_scores, 0.0)
        if float(np.max(clamped)) == 0.0 and float(np.max(overlaps)) > 0.0:
            # Tiny-corpus IDF collapse fallback: symmetric multiset F1
            return np.clip(f1_multiset, 0.0, 1.0).astype(np.float32)

        avgdl = float(self._bm25.avgdl) if self._bm25.avgdl > 0 else 1.0
        k1 = float(self._bm25.k1)
        b = float(self._bm25.b)
        length_norm = k1 * (1.0 - b + b * (q_len / avgdl))
        unseen_idf = max(math.log((n_docs + 0.5) / 1.5 + 1.0), self._max_idf, 1.0)

        self_bm25 = 0.0
        for tok in q_tokens:
            idf = self._bm25.idf.get(tok)
            eff_idf = max(float(idf), 0.0) if idf is not None else unseen_idf
            tf = q_counter[tok]
            self_bm25 += eff_idf * (tf * (k1 + 1.0)) / (tf + length_norm)

        if self_bm25 <= 0.0:
            return np.clip(f1_multiset, 0.0, 1.0).astype(np.float32)

        bm25_abs = np.clip(clamped / self_bm25, 0.0, 1.0)
        combined = np.sqrt(bm25_abs * f1_multiset)
        return np.clip(combined, 0.0, 1.0).astype(np.float32)
