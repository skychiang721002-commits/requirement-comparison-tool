from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "需求比對工具 API"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./data/requirements.db"

    # Embedding provider: "sentence_transformers" (production) or "mock" (tests/offline dev)
    embedding_provider: str = "sentence_transformers"
    embedding_model: str = "microsoft/harrier-oss-v1-270m"
    embedding_local_files_only: bool = False
    embedding_query_instruction: str = (
        "Given a customer technical requirement, retrieve similar historical requirements "
        "with relevant classification and Q&A records."
    )
    embedding_device: str = "auto"
    embedding_batch_size: int = 8
    embedding_max_seq_length: int = 512
    embedding_cpu_threads: int = 0
    embedding_mock_dim: int = 128

    hybrid_semantic_weight: float = 0.65
    hybrid_lexical_weight: float = 0.35

    frontend_dist_dir: str | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
