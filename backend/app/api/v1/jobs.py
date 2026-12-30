import io
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.jobs import JobStatusResponse
from app.services.excel_service import export_batch_compare_xlsx
from app.services.job_manager import job_manager

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[JobStatusResponse])
def list_jobs() -> list[JobStatusResponse]:
    return job_manager.list_jobs()


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job(job_id: str) -> JobStatusResponse:
    job = job_manager.get_job(job_id, include_result=True)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
def cancel_job(job_id: str) -> JobStatusResponse:
    job = job_manager.cancel_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.get("/{job_id}/export")
def export_job_result(job_id: str) -> StreamingResponse:
    job = job_manager.get_job(job_id, include_result=False)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    export_data = job_manager.get_export_data(job_id)
    if export_data is None:
        raise HTTPException(status_code=409, detail="Job result is not available for Excel export.")
    payload, download_name = export_data
    xlsx_bytes = export_batch_compare_xlsx(payload)
    encoded_name = quote(download_name)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )
