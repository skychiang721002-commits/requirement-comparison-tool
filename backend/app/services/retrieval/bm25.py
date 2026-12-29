import numpy as np
from rank_bm25 import BM25Okapi

from app.services.text_normalizer import tokenize_for_bm25


class BM25Scorer:
    """BM25Okapi scorer with safe handling for empty, single-document, and small corpora."""

    def __init__(self, documents: list[str]) -> None:
        self._tokenized_docs: list[list[str]] = [tokenize_for_bm25(doc) for doc in documents]
        self._doc_sets: list[set[str]] = [set(tokens) for tokens in self._tokenized_docs]
        self._has_tokens = any(self._tokenized_docs)
        self._bm25: BM25Okapi | None = None
        if self._has_tokens:
            self._bm25 = BM25Okapi(self._tokenized_docs)

    def score(self, query: str) -> np.ndarray:
        n_docs = len(self._tokenized_docs)
        if n_docs == 0:
            return np.zeros(0, dtype=np.float32)

        q_tokens = tokenize_for_bm25(query)
        if not q_tokens or not self._has_tokens or self._bm25 is None:
            return np.zeros(n_docs, dtype=np.float32)

        raw_scores = np.asarray(self._bm25.get_scores(q_tokens), dtype=np.float32)
        # Clamp negative IDF artifacts on tiny corpora (1-2 docs)
        clamped = np.maximum(raw_scores, 0.0)
        max_val = float(np.max(clamped))
        if max_val > 0.0:
            # Smooth combination avoids giving 1.0 to an accidental weak match while scaling top hit
            normalized = clamped / (max_val if max_val >= 1.0 else (clamped + 1.0))
            return np.clip(normalized, 0.0, 1.0).astype(np.float32)

        # Fallback overlap ratio when BM25Okapi IDF collapses on 1-2 doc corpora
        q_set = set(q_tokens)
        overlaps = np.array(
            [len(q_set & doc_set) / len(q_set) for doc_set in self._doc_sets],
            dtype=np.float32,
        )
        return np.clip(overlaps, 0.0, 1.0)
