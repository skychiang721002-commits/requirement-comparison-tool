import os
import re
from pathlib import Path

import numpy as np

from app.services.embedding.base import EmbeddingProvider
from app.services.text_normalizer import normalize_for_indexing

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _looks_like_local_path(value: str) -> bool:
    return (
        value.startswith(".")
        or value.startswith("/")
        or value.startswith("\\")
        or "\\" in value
        or bool(_WINDOWS_DRIVE_RE.match(value))
    )


class SentenceTransformerProvider(EmbeddingProvider):
    """Sentence-Transformers provider supporting Harrier-OSS-v1, Qwen3-Embedding, and Arctic-Embed.

    Defaults to ``microsoft/harrier-oss-v1-270m``, which requires instruction-formatted queries:
        Instruct: <task description>
        Query: <query text>
    while documents are encoded without prefix.
    """

    provider_name = "sentence_transformers"

    def __init__(
        self,
        model_name: str = "microsoft/harrier-oss-v1-270m",
        query_instruction: str = (
            "Given a customer technical requirement, retrieve similar historical requirements "
            "with relevant classification and Q&A records."
        ),
        device: str = "auto",
        local_files_only: bool = False,
        batch_size: int = 8,
        max_seq_length: int = 512,
        cpu_threads: int = 0,
    ) -> None:
        self.model_name = model_name
        self.query_instruction = query_instruction.strip()
        self.device = device
        self.local_files_only = local_files_only
        self.batch_size = max(1, batch_size)
        self.max_seq_length = max(0, max_seq_length)
        self.cpu_threads = max(0, cpu_threads)
        self._model = None
        self._dim: int | None = None

    def _load_model(self):
        if self._model is not None:
            return self._model

        kwargs: dict[str, object] = {}
        if self.local_files_only:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            if _looks_like_local_path(self.model_name) and not Path(self.model_name).exists():
                raise RuntimeError(
                    f"Offline model directory not found: {self.model_name}. "
                    "Please check EMBEDDING_MODEL in backend/.env or re-run model download."
                )
            kwargs["local_files_only"] = True

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is not installed. Install embedding extras with: "
                '`pip install -e ".[embedding]"` (or set EMBEDDING_PROVIDER=mock for tests).'
            ) from exc

        if self.cpu_threads > 0:
            try:
                import torch

                torch.set_num_threads(self.cpu_threads)
            except ImportError:
                pass

        if self.device and self.device != "auto":
            kwargs["device"] = self.device
        self._model = SentenceTransformer(self.model_name, **kwargs)
        if self.max_seq_length > 0:
            self._model.max_seq_length = self.max_seq_length
        self._dim = int(self._model.get_sentence_embedding_dimension())
        return self._model

    @property
    def dimension(self) -> int:
        if self._dim is None:
            self._load_model()
        return self._dim or 0

    def _format_query(self, text: str) -> str:
        cleaned = normalize_for_indexing(text)
        lower_name = self.model_name.lower()
        if "harrier" in lower_name or "qwen3-embedding" in lower_name:
            return f"Instruct: {self.query_instruction}\nQuery: {cleaned}"
        if "arctic-embed" in lower_name and "v2" in lower_name:
            return f"query: {cleaned}"
        if "arctic-embed" in lower_name:
            return f"Represent this sentence for searching relevant passages: {cleaned}"
        if self.query_instruction:
            return f"Instruct: {self.query_instruction}\nQuery: {cleaned}"
        return cleaned

    def _encode(self, texts: list[str]) -> np.ndarray:
        model = self._load_model()
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        vectors = model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        cleaned = [normalize_for_indexing(text) for text in texts]
        return self._encode(cleaned)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        formatted = [self._format_query(text) for text in texts]
        return self._encode(formatted)
