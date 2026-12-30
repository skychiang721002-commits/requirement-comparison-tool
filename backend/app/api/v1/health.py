from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import QAItem, Requirement, RequirementEmbedding
from app.db.session import get_db
from app.schemas.health import HealthResponse, RebuildIndexResponse
from app.services.embedding.factory import get_embedding_provider
from app.services.requirement_service import rebuild_all_embeddings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    req_count = int(db.scalar(select(func.count(Requirement.id))) or 0)
    emb_count = int(db.scalar(select(func.count(RequirementEmbedding.requirement_id))) or 0)
    qa_count = int(db.scalar(select(func.count(QAItem.id))) or 0)
    provider = get_embedding_provider(settings)
    backend_name = make_url(settings.database_url).get_backend_name()

    return HealthResponse(
        status="ok",
        version=settings.app_version,
        database_backend=backend_name,
        requirement_count=req_count,
        embedding_count=emb_count,
        qa_count=qa_count,
        embedding_provider=provider.provider_name,
        embedding_model=provider.model_name,
        hybrid_semantic_weight=settings.hybrid_semantic_weight,
        hybrid_lexical_weight=settings.hybrid_lexical_weight,
        offline_mode=settings.embedding_local_files_only,
        frontend_served=bool(getattr(request.app.state, "frontend_served", False)),
    )


@router.post("/index/rebuild", response_model=RebuildIndexResponse)
def rebuild_index(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RebuildIndexResponse:
    provider = get_embedding_provider(settings)
    try:
        count = rebuild_all_embeddings(db, provider)
        dim = provider.dimension
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return RebuildIndexResponse(
        rebuilt_count=count,
        embedding_provider=provider.provider_name,
        embedding_model=provider.model_name,
        dimension=dim,
    )
