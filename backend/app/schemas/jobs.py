from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

JobType = Literal["import", "rebuild", "batch_compare"]
JobState = Literal["queued", "running", "completed", "failed", "cancelled"]


class JobStatusResponse(BaseModel):
    job_id: str
    job_type: JobType
    status: JobState
    title: str
    phase: str
    message: str
    processed: int
    total: int
    percent: float
    elapsed_sec: float
    eta_sec: float | None = None
    created_at: datetime
    updated_at: datetime
    can_export: bool = False
    result: dict[str, Any] | None = None
    error: str | None = None
