from app.core.config import Settings, get_settings
from app.services.embedding.base import EmbeddingProvider
from app.services.embedding.harrier import SentenceTransformerProvider
from app.services.embedding.mock import HashEmbeddingProvider

_cached_provider: EmbeddingProvider | None = None


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    global _cached_provider
    cfg = settings or get_settings()

    if _cached_provider is not None:
        return _cached_provider

    provider_key = cfg.embedding_provider.strip().lower()
    if provider_key == "mock":
        _cached_provider = HashEmbeddingProvider(
            model_name=f"mock-hash-{cfg.embedding_mock_dim}d",
            dim=cfg.embedding_mock_dim,
        )
    elif provider_key in {"sentence_transformers", "harrier", "local"}:
        _cached_provider = SentenceTransformerProvider(
            model_name=cfg.embedding_model,
            query_instruction=cfg.embedding_query_instruction,
            device=cfg.embedding_device,
            local_files_only=cfg.embedding_local_files_only,
            batch_size=cfg.embedding_batch_size,
            max_seq_length=cfg.embedding_max_seq_length,
            cpu_threads=cfg.embedding_cpu_threads,
        )
    else:
        raise ValueError(
            f"Unsupported EMBEDDING_PROVIDER '{cfg.embedding_provider}'. "
            "Use 'sentence_transformers' or 'mock'."
        )
    return _cached_provider


def reset_embedding_provider() -> None:
    """Clear the cached embedding provider (used by tests when switching settings)."""
    global _cached_provider
    _cached_provider = None
