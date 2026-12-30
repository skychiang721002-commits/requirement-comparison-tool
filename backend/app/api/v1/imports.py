import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import ImportBatch
from app.db.session import get_db
from app.schemas.imports import (
    ImportBatchOut,
    ImportCommitResponse,
    ImportPreviewResponse,
    QAImportCommitResponse,
)
from app.services.embedding.factory import get_embedding_provider
from app.services.excel_service import (
    commit_qa_import,
    commit_sa_import,
    generate_qa_template_xlsx,
    generate_sa_template_xlsx,
    inspect_tabular_file,
)

router = APIRouter(prefix="/imports", tags=["imports"])


@router.get("/template")
def download_template() -> StreamingResponse:
    xlsx_bytes = generate_sa_template_xlsx()
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="sa_import_template.xlsx"'},
    )


@router.get("/qa-template")
def download_qa_template() -> StreamingResponse:
    xlsx_bytes = generate_qa_template_xlsx()
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="qa_import_template.xlsx"'},
    )


@router.get("/batches", response_model=list[ImportBatchOut])
def list_import_batches(db: Session = Depends(get_db)) -> list[ImportBatchOut]:
    stmt = select(ImportBatch).order_by(ImportBatch.id.desc()).limit(50)
    return list(db.scalars(stmt).all())


@router.post("/preview", response_model=ImportPreviewResponse)
async def preview_import(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
) -> ImportPreviewResponse:
    raw = await file.read()
    filename = file.filename or "upload.xlsx"
    try:
        return inspect_tabular_file(raw, filename, sheet_name=sheet_name or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/commit", response_model=ImportCommitResponse)
async def commit_import(
    file: UploadFile = File(...),
    source_project: str = Form(default="default"),
    sheet_name: str | None = Form(default=None),
    column_mapping: str | None = Form(default=None),
    skip_headings: bool = Form(default=True),
    replace_project: bool = Form(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ImportCommitResponse:
    raw = await file.read()
    filename = file.filename or "upload.xlsx"
    provider = get_embedding_provider(settings)
    try:
        return commit_sa_import(
            db=db,
            content=raw,
            filename=filename,
            source_project=source_project.strip() or "default",
            provider=provider,
            sheet_name=sheet_name or None,
            column_mapping_json=column_mapping or None,
            skip_headings=skip_headings,
            replace_project=replace_project,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/qa", response_model=QAImportCommitResponse)
async def commit_qa_import_endpoint(
    file: UploadFile = File(...),
    source_project: str | None = Form(default=None),
    sheet_name: str | None = Form(default=None),
    id_col: str | None = Form(default=None),
    question_col: str | None = Form(default=None),
    answer_col: str | None = Form(default=None),
    notes_col: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> QAImportCommitResponse:
    raw = await file.read()
    filename = file.filename or "qa_import.xlsx"
    try:
        return commit_qa_import(
            db=db,
            content=raw,
            filename=filename,
            sheet_name=sheet_name or None,
            id_col=id_col or None,
            question_col=question_col or None,
            answer_col=answer_col or None,
            notes_col=notes_col or None,
            source_project=(source_project or "").strip() or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
