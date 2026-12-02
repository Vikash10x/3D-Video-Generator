"""Asynchronous background job runner with thread-safe status tracking and cooperative cancellation."""

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
import threading
from typing import Callable, Dict, List, Optional
import uuid

import httpx
from loguru import logger

from app.config import Settings, get_settings
from app.schemas import JobRecord, JobStage, JobStatus, ProcessingMode

TERMINAL_STATUSES = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}


class JobCancelledError(Exception):
    """Raised inside a worker when cooperative cancellation is detected."""


class JobContext:
    """Execution context passed to background worker functions."""

    def __init__(self, manager: "JobManager", job_id: str) -> None:
        self._manager = manager
        self.job_id = job_id

    @property
    def record(self) -> JobRecord:
        rec = self._manager.get_job(self.job_id)
        if rec is None:
            raise KeyError(f"Job '{self.job_id}' not found")
        return rec

    def is_cancelled(self) -> bool:
        return self._manager.is_cancel_requested(self.job_id)

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled():
            raise JobCancelledError("Job cancelled by request.")

    def update_stage(self, stage: JobStage, progress: int) -> JobRecord:
        self.raise_if_cancelled()
        return self._manager.update_progress(self.job_id, stage=stage, progress=progress)


WorkerCallable = Callable[[JobContext], None]


class JobManager:
    """
    Single-worker ThreadPoolExecutor job runner with thread-safe state,
    monotonic progress validation, cooperative cancellation, and optional callbacks.
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or get_settings()
        self._lock = threading.RLock()
        self._jobs: Dict[str, JobRecord] = {}
        self._futures: Dict[str, Future] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, self._settings.job_max_workers),
            thread_name_prefix="v2r-job-worker",
        )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def submit_job(
        self,
        processing_mode: ProcessingMode,
        input_video_ref: str,
        worker_fn: WorkerCallable,
        project_id: Optional[str] = None,
        user_id: Optional[str] = None,
        job_id: Optional[str] = None,
    ) -> JobRecord:
        """Register a new job and enqueue it on the single-worker pool."""
        jid = job_id or f"job_{uuid.uuid4()}"
        record = JobRecord(
            job_id=jid,
            project_id=project_id,
            user_id=user_id,
            processing_mode=processing_mode,
            input_video_ref=input_video_ref,
            status=JobStatus.QUEUED,
            current_stage=JobStage.QUEUED,
            progress=0,
            created_at=self._now(),
        )

        with self._lock:
            self._jobs[jid] = record
            initial_snapshot = record.model_copy(deep=True)
            future = self._executor.submit(self._run_job, jid, worker_fn)
            self._futures[jid] = future

        logger.info(
            "Job created: job_id={} mode={} ref={}",
            jid,
            processing_mode.value,
            input_video_ref,
        )
        return initial_snapshot

    def get_job(self, job_id: str) -> Optional[JobRecord]:
        with self._lock:
            rec = self._jobs.get(job_id)
            return rec.model_copy(deep=True) if rec else None

    def list_jobs(self) -> List[JobRecord]:
        with self._lock:
            return [rec.model_copy(deep=True) for rec in self._jobs.values()]

    def is_cancel_requested(self, job_id: str) -> bool:
        with self._lock:
            rec = self._jobs.get(job_id)
            return bool(rec and rec.cancel_requested)

    def update_progress(
        self,
        job_id: str,
        stage: JobStage,
        progress: int,
    ) -> JobRecord:
        """Update job stage and progress, enforcing bounds [0, 100] and monotonicity."""
        if not isinstance(progress, int) or progress < 0 or progress > 100:
            raise ValueError(f"Progress must be an integer between 0 and 100, got {progress}")

        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                raise KeyError(f"Job '{job_id}' not found")
            if rec.status in TERMINAL_STATUSES:
                raise ValueError(f"Cannot update terminal job '{job_id}' ({rec.status.value})")
            if progress < rec.progress:
                raise ValueError(
                    f"Progress must be monotonic ({progress} < {rec.progress})"
                )

            rec.current_stage = stage
            rec.progress = progress
            snapshot = rec.model_copy(deep=True)

        logger.info(
            "Job stage update: job_id={} stage={} progress={}%",
            job_id,
            stage.value,
            progress,
        )
        self._send_callback(snapshot)
        return snapshot

    def cancel_job(self, job_id: str) -> Optional[JobRecord]:
        """
        Request cancellation for a queued or running job.
        Queued jobs whose future has not started are marked cancelled immediately.
        Running jobs receive a cooperative cancellation flag checked between stages.
        """
        snapshot: Optional[JobRecord] = None
        should_callback = False

        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return None

            if rec.status in TERMINAL_STATUSES:
                return rec.model_copy(deep=True)

            rec.cancel_requested = True
            future = self._futures.get(job_id)

            if rec.status == JobStatus.QUEUED and future is not None and future.cancel():
                rec.status = JobStatus.CANCELLED
                rec.completed_at = self._now()
                should_callback = True
                logger.info("Queued job cancelled: job_id={}", job_id)
            else:
                logger.info("Cancellation requested for running job: job_id={}", job_id)

            snapshot = rec.model_copy(deep=True)

        if should_callback and snapshot is not None:
            self._send_callback(snapshot)
        return snapshot

    def _run_job(self, job_id: str, worker_fn: WorkerCallable) -> None:
        """Internal worker wrapper executed on the single-worker ThreadPoolExecutor."""
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            if rec.cancel_requested or rec.status == JobStatus.CANCELLED:
                rec.status = JobStatus.CANCELLED
                rec.completed_at = rec.completed_at or self._now()
                snapshot = rec.model_copy(deep=True)
                self._send_callback(snapshot)
                return

            rec.status = JobStatus.RUNNING
            rec.started_at = self._now()
            start_snapshot = rec.model_copy(deep=True)

        logger.info("Job started: job_id={} mode={}", job_id, start_snapshot.processing_mode.value)
        self._send_callback(start_snapshot)

        ctx = JobContext(self, job_id)
        try:
            result = worker_fn(ctx)
            ctx.raise_if_cancelled()

            with self._lock:
                rec = self._jobs[job_id]
                if isinstance(result, dict) and isinstance(result.get("output_files"), list):
                    rec.output_files = result["output_files"]
                rec.status = JobStatus.COMPLETED
                rec.current_stage = JobStage.COMPLETED
                rec.progress = 100
                rec.completed_at = self._now()
                done_snapshot = rec.model_copy(deep=True)

            logger.info("Job completed: job_id={}", job_id)
            self._send_callback(done_snapshot)

        except JobCancelledError:
            with self._lock:
                rec = self._jobs[job_id]
                rec.status = JobStatus.CANCELLED
                rec.completed_at = self._now()
                cancel_snapshot = rec.model_copy(deep=True)

            logger.info("Job cancelled cooperatively: job_id={}", job_id)
            self._send_callback(cancel_snapshot)

        except Exception as exc:
            with self._lock:
                rec = self._jobs[job_id]
                rec.status = JobStatus.FAILED
                rec.error_message = str(exc) or "Worker execution failed"
                rec.completed_at = self._now()
                fail_snapshot = rec.model_copy(deep=True)

            logger.error("Job failed: job_id={} error={}", job_id, fail_snapshot.error_message)
            self._send_callback(fail_snapshot)

    def _send_callback(self, record: JobRecord) -> None:
        """Send optional HTTP status callback to Node.js backend without crashing worker."""
        if not self._settings.callback_enabled or not self._settings.callback_url:
            return

        headers = {"Content-Type": "application/json"}
        secret = (self._settings.callback_secret or "").strip()
        if secret:
            headers["X-Internal-Token"] = secret

        payload = {
            "job_id": record.job_id,
            "project_id": record.project_id,
            "user_id": record.user_id,
            "processing_mode": record.processing_mode.value,
            "status": record.status.value,
            "current_stage": record.current_stage.value,
            "progress": record.progress,
            "error_message": record.error_message,
            "output_files": record.output_files,
        }

        try:
            with httpx.Client(timeout=self._settings.callback_timeout_seconds) as client:
                response = client.post(self._settings.callback_url, json=payload, headers=headers)
                if response.status_code >= 400:
                    logger.warning(
                        "Backend callback returned HTTP {} for job_id={}",
                        response.status_code,
                        record.job_id,
                    )
        except Exception as exc:
            logger.warning(
                "Backend callback failed for job_id={}: {}",
                record.job_id,
                type(exc).__name__,
            )

    def shutdown(self, wait: bool = False) -> None:
        self._executor.shutdown(wait=wait)
