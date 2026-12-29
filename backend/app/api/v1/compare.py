import io
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.compare import (
    BatchCompareResponse,
    CompareFilters,
    CompareRequest,
    CompareResponse,
    MatchItem,
)
from app.services.embedding.factory import get_embedding_provider
from app.services.excel_service import export_batch_compare_xlsx, run_batch_compare
from app.services.requirement_service import load_candidates, serialize_requirement
from app.services.retrieval.hybrid import HybridRetriever
from app.services.text_normalizer import normalize_for_indexing

router = APIRouter(prefix="/compare", tags=["compare"])


@router.post("", response_model=CompareResponse)
def compare_single(
    payload: CompareRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CompareResponse:
    provider = get_embedding_provider(settings)
    candidates = load_candidates(db, payload.filters)
    retriever = HybridRetriever(
        provider=provider,
        default_semantic_weight=settings.hybrid_semantic_weight,
        default_lexical_weight=settings.hybrid_lexical_weight,
    )
    try:
        batch_matches, eff_sem, eff_lex = retriever.compare_batch(
            queries=[payload.query],
            candidates=candidates,
            top_k=payload.top_k,
            min_score=payload.min_score,
            semantic_weight=payload.semantic_weight,
            lexical_weight=payload.lexical_weight,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    scored = batch_matches[0] if batch_matches else []
    matches = [
        MatchItem(
            rank=m.rank,
            score=m.score,
            semantic_score=m.semantic_score,
            lexical_score=m.lexical_score,
            matched_terms=m.matched_terms,
            requirement=serialize_requirement(m.requirement),
        )
        for m in scored
    ]
    return CompareResponse(
        query=payload.query,
        normalized_query=normalize_for_indexing(payload.query),
        total_candidates=len(candidates),
        semantic_weight=eff_sem,
        lexical_weight=eff_lex,
        embedding_provider=provider.provider_name,
        embedding_model=provider.model_name,
        matches=matches,
    )


async def _handle_batch_compare(
    file: UploadFile,
    sheet_name: str | None,
    content_col: str | None,
    id_col: str | None,
    type_col: str | None,
    skip_headings: bool,
    top_k: int,
    min_score: float,
    semantic_weight: float | None,
    lexical_weight: float | None,
    source_project: str | None,
    category_sa: str | None,
    db: Session,
    settings: Settings,
) -> BatchCompareResponse:
    raw = await file.read()
    filename = file.filename or "requirements.xlsx"
    provider = get_embedding_provider(settings)
    filters = CompareFilters(
        source_project=source_project or None,
        category_sa=category_sa or None,
    )
    try:
        return run_batch_compare(
            db=db,
            content=raw,
            filename=filename,
            provider=provider,
            default_semantic_weight=settings.hybrid_semantic_weight,
            default_lexical_weight=settings.hybrid_lexical_weight,
            sheet_name=sheet_name or None,
            content_col=content_col or None,
            id_col=id_col or None,
            type_col=type_col or None,
            skip_headings=skip_headings,
            top_k=top_k,
            min_score=min_score,
            semantic_weight=semantic_weight,
            lexical_weight=lexical_weight,
            filters=filters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/batch", response_model=BatchCompareResponse)
async def compare_batch_endpoint(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
    content_col: str | None = Form(default=None),
    id_col: str | None = Form(default=None),
    type_col: str | None = Form(default=None),
    skip_headings: bool = Form(default=True),
    top_k: int = Form(default=3, ge=1, le=20),
    min_score: float = Form(default=0.0, ge=0.0, le=1.0),
    semantic_weight: float | None = Form(default=None, ge=0.0, le=1.0),
    lexical_weight: float | None = Form(default=None, ge=0.0, le=1.0),
    source_project: str | None = Form(default=None),
    category_sa: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BatchCompareResponse:
    return await _handle_batch_compare(
        file,
        sheet_name,
        content_col,
        id_col,
        type_col,
        skip_headings,
        top_k,
        min_score,
        semantic_weight,
        lexical_weight,
        source_project,
        category_sa,
        db,
        settings,
    )


@router.post("/batch/export")
async def compare_batch_export_endpoint(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
    content_col: str | None = Form(default=None),
    id_col: str | None = Form(default=None),
    type_col: str | None = Form(default=None),
    skip_headings: bool = Form(default=True),
    top_k: int = Form(default=3, ge=1, le=20),
    min_score: float = Form(default=0.0, ge=0.0, le=1.0),
    semantic_weight: float | None = Form(default=None, ge=0.0, le=1.0),
    lexical_weight: float | None = Form(default=None, ge=0.0, le=1.0),
    source_project: str | None = Form(default=None),
    category_sa: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    result = await _handle_batch_compare(
        file,
        sheet_name,
        content_col,
        id_col,
        type_col,
        skip_headings,
        top_k,
        min_score,
        semantic_weight,
        lexical_weight,
        source_project,
        category_sa,
        db,
        settings,
    )
    xlsx_bytes = export_batch_compare_xlsx(result)
    base_name = (file.filename or "comparison").rsplit(".", 1)[0]
    download_name = f"{base_name}_compared.xlsx"
    encoded_name = quote(download_name)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )
