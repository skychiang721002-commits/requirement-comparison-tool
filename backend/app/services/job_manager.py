import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.core.exceptions import JobCancelledError
from app.schemas.jobs import JobState, JobStatusResponse, JobType

_MAX_JOBS_KEPT = 25
_MAX_EXPORT_PAYLOADS = 5
_LOG_INTERVAL_SEC = 2.0


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class _JobRecord:
    job_id: str
    job_type: JobType
    status: JobState
    title: str
    phase: str
    message: str
    processed: int
    total: int
    created_at: datetime
    updated_at: datetime
    started_monotonic: float | None = None
    work_started_monotonic: float | None = None
    finished_monotonic: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    export_payload: Any | None = None
    export_filename: str | None = None
    last_log_monotonic: float = 0.0
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def _compute_metrics(self) -> tuple[float, float, float | None]:
        if self.total <= 0:
            percent = 100.0 if self.status == "completed" else 0.0
        elif self.status == "completed":
            percent = 100.0
        else:
            percent = round(min(100.0, max(0.0, (self.processed / self.total) * 100.0)), 1)

        if self.started_monotonic is None:
            elapsed = 0.0
        elif self.finished_monotonic is not None:
            elapsed = max(0.0, self.finished_monotonic - self.started_monotonic)
        else:
            elapsed = max(0.0, time.monotonic() - self.started_monotonic)
        elapsed_sec = round(elapsed, 1)

        if self.status == "completed":
            return percent, elapsed_sec, 0.0
        if (
            self.status != "running"
            or self.work_started_monotonic is None
            or self.processed <= 0
            or self.total <= self.processed
        ):
            return percent, elapsed_sec, None

        work_elapsed = max(0.001, time.monotonic() - self.work_started_monotonic)
        rate = self.processed / work_elapsed
        if rate <= 0:
            return percent, elapsed_sec, None
        remaining = max(0, self.total - self.processed)
        eta_sec = round(remaining / rate, 1)
        return percent, elapsed_sec, eta_sec

    def to_response(self, *, include_result: bool = True) -> JobStatusResponse:
        percent, elapsed_sec, eta_sec = self._compute_metrics()
        return JobStatusResponse(
            job_id=self.job_id,
            job_type=self.job_type,
            status=self.status,
            title=self.title,
            phase=self.phase,
            message=self.message,
            processed=self.processed,
            total=self.total,
            percent=percent,
            elapsed_sec=elapsed_sec,
            eta_sec=eta_sec,
            created_at=self.created_at,
            updated_at=self.updated_at,
            can_export=self.export_payload is not None and self.export_filename is not None,
            result=self.result if include_result else None,
            error=self.error,
        )


class JobContext:
    """Handle passed into background worker functions for progress & cancellation."""

    def __init__(self, manager: "JobManager", job_id: str, cancel_event: threading.Event) -> None:
        self._manager = manager
        self.job_id = job_id
        self.cancel_event = cancel_event

    def update(
        self,
        processed: int,
        total: int,
        message: str,
        *,
        phase: str = "processing",
        start_work_timer: bool = False,
    ) -> None:
        self._manager._update_progress(
            self.job_id,
            processed=processed,
            total=total,
            message=message,
            phase=phase,
            start_work_timer=start_work_timer,
        )

    def set_export(self, payload: Any, filename: str) -> None:
        self._manager._set_export_data(self.job_id, payload, filename)


WorkerFn = Callable[[JobContext], tuple[dict[str, Any] | None, str]]


class JobManager:
    """In-memory single-worker queue for CPU-bound embedding & batch compare tasks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, _JobRecord] = {}
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embedding-job")

    def _prune_locked(self) -> None:
        ordered = sorted(self._jobs.values(), key=lambda r: r.created_at, reverse=True)
        # Keep export payloads only for the latest N completed batch compare jobs.
        export_kept = 0
        for rec in ordered:
            if rec.export_payload is not None:
                export_kept += 1
                if export_kept > _MAX_EXPORT_PAYLOADS:
                    rec.export_payload = None
                    rec.export_filename = None

        if len(ordered) <= _MAX_JOBS_KEPT:
            return
        for rec in ordered[_MAX_JOBS_KEPT:]:
            if rec.status in {"completed", "failed", "cancelled"}:
                self._jobs.pop(rec.job_id, None)

    def submit(
        self,
        *,
        job_type: JobType,
        title: str,
        total: int,
        worker_fn: WorkerFn,
    ) -> JobStatusResponse:
        now = _utcnow()
        job_id = uuid4().hex[:12]
        record = _JobRecord(
            job_id=job_id,
            job_type=job_type,
            status="queued",
            title=title,
            phase="queued",
            message="已加入排程，準備開始...",
            processed=0,
            total=max(0, total),
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._jobs[job_id] = record
            self._prune_locked()
            snapshot = record.to_response(include_result=True)

        self._executor.submit(self._run_job, job_id, worker_fn)
        return snapshot

    def _update_progress(
        self,
        job_id: str,
        *,
        processed: int,
        total: int,
        message: str,
        phase: str,
        start_work_timer: bool,
    ) -> None:
        log_line: str | None = None
        now_mono = time.monotonic()
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None or rec.status not in {"queued", "running"}:
                return
            rec.processed = max(0, processed)
            rec.total = max(0, total)
            rec.phase = phase
            if rec.cancel_event.is_set():
                rec.message = "正在中止（保留已完成進度）..."
            else:
                rec.message = message
            rec.updated_at = _utcnow()
            if (start_work_timer or rec.processed > 0) and rec.work_started_monotonic is None:
                rec.work_started_monotonic = now_mono

            should_log = (
                rec.last_log_monotonic == 0.0
                or (now_mono - rec.last_log_monotonic) >= _LOG_INTERVAL_SEC
                or (rec.total > 0 and rec.processed >= rec.total)
            )
            if should_log:
                rec.last_log_monotonic = now_mono
                pct, elapsed, eta = rec._compute_metrics()
                eta_text = f"{eta:.1f}s" if eta is not None else "--"
                log_line = (
                    f"[Job {rec.job_id}] {rec.job_type}: "
                    f"{rec.processed}/{rec.total} ({pct:.1f}%) | "
                    f"elapsed {elapsed:.1f}s | ETA {eta_text}"
                )

        if log_line is not None:
            print(log_line, flush=True)

    def _set_export_data(self, job_id: str, payload: Any, filename: str) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            rec.export_payload = payload
            rec.export_filename = filename
            self._prune_locked()

    def _run_job(self, job_id: str, worker_fn: WorkerFn) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            if rec.cancel_event.is_set():
                now_mono = time.monotonic()
                rec.status = "cancelled"
                rec.phase = "cancelled"
                rec.message = "任務已於開始前中止。"
                rec.started_monotonic = now_mono
                rec.finished_monotonic = now_mono
                rec.updated_at = _utcnow()
                print(f"[Job {job_id}] cancelled before start", flush=True)
                return
            rec.status = "running"
            rec.phase = "starting"
            rec.message = "正在準備工作環境..."
            rec.started_monotonic = time.monotonic()
            rec.updated_at = _utcnow()
            cancel_event = rec.cancel_event
            job_type = rec.job_type

        print(f"[Job {job_id}] {job_type}: started", flush=True)
        ctx = JobContext(self, job_id, cancel_event)
        try:
            result_dict, final_message = worker_fn(ctx)
        except JobCancelledError:
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec is not None:
                    rec.status = "cancelled"
                    rec.phase = "cancelled"
                    rec.message = "任務已中止。"
                    rec.finished_monotonic = time.monotonic()
                    rec.updated_at = _utcnow()
            print(f"[Job {job_id}] {job_type}: cancelled", flush=True)
            return
        except Exception as exc:
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec is not None:
                    rec.status = "failed"
                    rec.phase = "failed"
                    rec.error = str(exc)
                    rec.message = f"執行失敗：{exc}"
                    rec.finished_monotonic = time.monotonic()
                    rec.updated_at = _utcnow()
            print(f"[Job {job_id}] {job_type}: FAILED - {exc}", flush=True)
            return

        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            rec.result = result_dict
            rec.finished_monotonic = time.monotonic()
            rec.updated_at = _utcnow()
            if rec.cancel_event.is_set():
                rec.status = "cancelled"
                rec.phase = "cancelled"
                rec.message = final_message or "任務已中止，已保留已完成進度。"
                state_label = "cancelled"
            else:
                rec.status = "completed"
                rec.phase = "completed"
                if rec.total > 0:
                    rec.processed = rec.total
                rec.message = final_message or "已完成。"
                state_label = "completed"
            pct, elapsed, _ = rec._compute_metrics()
            print(
                f"[Job {job_id}] {job_type}: {state_label} ({pct:.1f}%) in {elapsed:.1f}s",
                flush=True,
            )

    def get_job(self, job_id: str, *, include_result: bool = True) -> JobStatusResponse | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return None
            return rec.to_response(include_result=include_result)

    def list_jobs(self, limit: int = 20) -> list[JobStatusResponse]:
        with self._lock:
            ordered = sorted(self._jobs.values(), key=lambda r: r.created_at, reverse=True)
            return [rec.to_response(include_result=False) for rec in ordered[:limit]]

    def cancel_job(self, job_id: str) -> JobStatusResponse | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return None
            if rec.status in {"queued", "running"}:
                rec.cancel_event.set()
                if rec.status == "running":
                    rec.message = "正在中止（保留已完成進度）..."
                else:
                    rec.message = "已標記中止..."
                rec.updated_at = _utcnow()
            return rec.to_response(include_result=False)

    def get_export_data(self, job_id: str) -> tuple[Any, str] | None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None or rec.export_payload is None or rec.export_filename is None:
                return None
            return rec.export_payload, rec.export_filename

    def reset(self) -> None:
        with self._lock:
            self._jobs.clear()


job_manager = JobManager()
