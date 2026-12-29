from abc import ABC, abstractmethod

import numpy as np


class EmbeddingProvider(ABC):
    provider_name: str
    model_name: str

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Return embedding vector dimensionality."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> np.ndarray:
        """Encode historical requirement documents into L2-normalized float32 vectors (N, D)."""

    @abstractmethod
    def embed_queries(self, texts: list[str]) -> np.ndarray:
        """Encode incoming customer queries into L2-normalized float32 vectors (N, D)."""
