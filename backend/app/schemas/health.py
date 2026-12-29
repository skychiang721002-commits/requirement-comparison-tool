from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    version: str
    database_backend: str
    requirement_count: int
    embedding_count: int
    qa_count: int
    embedding_provider: str
    embedding_model: str
    hybrid_semantic_weight: float
    hybrid_lexical_weight: float


class RebuildIndexResponse(BaseModel):
    rebuilt_count: int
    embedding_provider: str
    embedding_model: str
    dimension: int
