from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import QAItem, Requirement, RequirementEmbedding
from app.db.session import get_db
from app.schemas.health import HealthResponse, RebuildIndexResponse
from app.schemas.jobs import JobStatusResponse
from app.services.embedding.factory import get_embedding_provider
from app.services.job_manager import JobContext, job_manager
from app.services.requirement_service import (
    count_requirements_for_rebuild,
    rebuild_all_embeddings,
)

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
    missing_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RebuildIndexResponse:
    provider = get_embedding_provider(settings)
    try:
        count = rebuild_all_embeddings(db, provider, missing_only=missing_only)
        dim = provider.dimension
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return RebuildIndexResponse(
        rebuilt_count=count,
        embedding_provider=provider.provider_name,
        embedding_model=provider.model_name,
        dimension=dim,
    )


@router.post("/index/rebuild-async", response_model=JobStatusResponse)
def rebuild_index_async(
    missing_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JobStatusResponse:
    provider = get_embedding_provider(settings)
    total = count_requirements_for_rebuild(db, provider.model_name, missing_only=missing_only)
    worker_session_factory = sessionmaker(
        bind=db.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    title = "補算缺漏向量索引" if missing_only else "重建全部向量索引"

    def _worker(ctx: JobContext) -> tuple[dict[str, object], str]:
        worker_db = worker_session_factory()
        try:
            def _progress(done: int, target_total: int, msg: str) -> None:
                start_timer = msg.startswith("模型已載入")
                phase = "loading_model" if msg.startswith("正在載入") else "embedding"
                ctx.update(
                    done,
                    target_total,
                    msg,
                    phase=phase,
                    start_work_timer=start_timer,
                )

            count = rebuild_all_embeddings(
                worker_db,
                provider,
                missing_only=missing_only,
                commit_per_batch=True,
                progress_callback=_progress,
                cancel_event=ctx.cancel_event,
            )
            dim = provider.dimension if count > 0 else 0
        finally:
            worker_db.close()

        response = RebuildIndexResponse(
            rebuilt_count=count,
            embedding_provider=provider.provider_name,
            embedding_model=provider.model_name,
            dimension=dim,
        )
        if ctx.cancel_event.is_set():
            final_msg = f"已中止：已保留 {count} / {total} 筆新向量。"
        elif count == 0:
            final_msg = "目前沒有需要補算的向量索引。"
        else:
            final_msg = f"已完成重建：{count} 筆向量索引（{provider.model_name}）。"
        return response.model_dump(mode="json"), final_msg

    return job_manager.submit(
        job_type="rebuild",
        title=title,
        total=total,
        worker_fn=_worker,
    )
