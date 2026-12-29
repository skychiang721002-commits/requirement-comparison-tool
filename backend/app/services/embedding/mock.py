import hashlib

import numpy as np

from app.services.embedding.base import EmbeddingProvider
from app.services.text_normalizer import normalize_for_indexing, tokenize_for_bm25


class HashEmbeddingProvider(EmbeddingProvider):
    """Deterministic, zero-download embedding provider for tests and lightweight local dev.

    Uses signed feature hashing over normalized tokens and character 3-grams to produce
    meaningful L2-normalized vectors without requiring PyTorch or model downloads.
    """

    provider_name = "mock"

    def __init__(self, model_name: str = "mock-hash-v1", dim: int = 128) -> None:
        self.model_name = model_name
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def _hash_feature(self, vec: np.ndarray, feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little", signed=False)
        idx = val % self._dim
        sign = 1.0 if (val & (1 << 63)) == 0 else -1.0
        vec[idx] += sign * weight

    def _embed_single(self, text: str) -> np.ndarray:
        vec = np.zeros(self._dim, dtype=np.float32)
        cleaned = normalize_for_indexing(text).lower()
        tokens = tokenize_for_bm25(cleaned)
        for tok in tokens:
            self._hash_feature(vec, f"w:{tok}", 2.0)
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    self._hash_feature(vec, f"c:{tok[i : i + 3]}", 0.35)
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32)
        return np.vstack([self._embed_single(text) for text in texts]).astype(np.float32)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        return self.embed_documents(texts)
