import io

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import ImportBatch, Requirement
from app.db.session import get_db
from app.schemas.imports import (
    ImportBatchOut,
    ImportCommitResponse,
    ImportPreviewResponse,
    QAImportCommitResponse,
)
from app.schemas.jobs import JobStatusResponse
from app.services.embedding.factory import get_embedding_provider
from app.services.excel_service import (
    commit_qa_import,
    commit_sa_import,
    generate_qa_template_xlsx,
    generate_sa_template_xlsx,
    inspect_tabular_file,
    stage_sa_import_rows,
)
from app.services.job_manager import JobContext, job_manager
from app.services.requirement_service import upsert_embedding_for_requirements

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


@router.post("/commit-async", response_model=JobStatusResponse)
async def commit_import_async(
    file: UploadFile = File(...),
    source_project: str = Form(default="default"),
    sheet_name: str | None = Form(default=None),
    column_mapping: str | None = Form(default=None),
    skip_headings: bool = Form(default=True),
    replace_project: bool = Form(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JobStatusResponse:
    raw = await file.read()
    filename = file.filename or "upload.xlsx"
    project_name = source_project.strip() or "default"
    try:
        batch, created_req_ids, qa_created_count, initial_warnings = stage_sa_import_rows(
            db=db,
            content=raw,
            filename=filename,
            source_project=project_name,
            sheet_name=sheet_name or None,
            column_mapping_json=column_mapping or None,
            skip_headings=skip_headings,
            replace_project=replace_project,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    provider = get_embedding_provider(settings)
    batch_id = batch.id
    batch_sheet = batch.sheet_name or ""
    batch_total_rows = batch.total_rows
    batch_imported_count = batch.imported_count
    batch_skipped_count = batch.skipped_count
    worker_session_factory = sessionmaker(
        bind=db.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    def _worker(ctx: JobContext) -> tuple[dict[str, object], str]:
        warnings = list(initial_warnings)
        embedded_count = 0
        total = len(created_req_ids)
        worker_db = worker_session_factory()
        try:
            if created_req_ids:
                stmt = (
                    select(Requirement)
                    .where(Requirement.id.in_(created_req_ids))
                    .order_by(Requirement.id)
                )
                reqs = list(worker_db.scalars(stmt).all())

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

                try:
                    embedded_count = upsert_embedding_for_requirements(
                        worker_db,
                        reqs,
                        provider,
                        commit_per_batch=True,
                        progress_callback=_progress,
                        cancel_event=ctx.cancel_event,
                    )
                except RuntimeError as exc:
                    warnings.append(
                        f"需求已匯入，但尚未產生向量（{exc}）。"
                        "安裝向量套件後可點擊「補算缺漏向量」。"
                    )
        finally:
            worker_db.close()

        if ctx.cancel_event.is_set():
            warnings.append(
                f"任務已手動中止，已完成 {embedded_count}/{total} 筆向量，"
                "可隨時點擊「補算缺漏向量」繼續。"
            )
            final_msg = (
                f"已中止：需求文字已儲存（{batch_imported_count} 筆），"
                f"已保留 {embedded_count} / {total} 筆向量。"
            )
        else:
            final_msg = (
                f"匯入完成：已儲存 {batch_imported_count} 筆需求，"
                f"建立 {embedded_count} 筆向量索引。"
            )

        response = ImportCommitResponse(
            batch_id=batch_id,
            filename=filename,
            source_project=project_name,
            sheet_name=batch_sheet,
            total_rows=batch_total_rows,
            imported_count=batch_imported_count,
            skipped_count=batch_skipped_count,
            qa_created_count=qa_created_count,
            embedded_count=embedded_count,
            embedding_model=provider.model_name,
            warnings=warnings,
        )
        return response.model_dump(mode="json"), final_msg

    return job_manager.submit(
        job_type="import",
        title=f"匯入 SA 資料庫：{filename}（{project_name}）",
        total=len(created_req_ids),
        worker_fn=_worker,
    )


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
