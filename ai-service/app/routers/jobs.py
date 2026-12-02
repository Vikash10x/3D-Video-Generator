"""FastAPI endpoints for queuing, inspecting, and cancelling AI processing jobs."""

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.config import get_settings
from app.pipelines.object_mesh import run_object_pipeline
from app.pipelines.scene_splat import run_scene_pipeline
from app.schemas import (
    JobCancelResponse,
    JobStatus,
    JobStatusResponse,
    JobSubmissionResponse,
    ProcessJobRequest,
    ProcessingMode,
)
from app.services.job_manager import JobManager
from app.services.video_probe import VideoValidationError, probe_and_validate_video
from app.utils.internal_auth import require_internal_service_auth
from app.utils.path_safety import PathSafetyError, resolve_safe_storage_path

JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{4,64}$")

router = APIRouter(
    tags=["Jobs"],
    dependencies=[Depends(require_internal_service_auth)],
)


def get_job_manager(request: Request) -> JobManager:
    manager = getattr(request.app.state, "job_manager", None)
    if manager is None:
        manager = JobManager(settings=get_settings())
        request.app.state.job_manager = manager
    return manager


def _validate_job_id(job_id: str) -> str:
    if not JOB_ID_PATTERN.match(job_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid job_id format.",
        )
    return job_id


async def _enqueue_pipeline_job(
    mode: ProcessingMode,
    payload: ProcessJobRequest,
    manager: JobManager,
) -> JobSubmissionResponse:
    settings = get_settings()

    try:
        safe_video_path = resolve_safe_storage_path(
            payload.file_path,
            storage_kind="uploads",
            settings=settings,
        )
    except PathSafetyError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        await probe_and_validate_video(safe_video_path, settings=settings)
    except VideoValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc

    job_id = f"job_{uuid.uuid4()}"
    try:
        workspace_dir = resolve_safe_storage_path(
            job_id,
            storage_kind="jobs",
            settings=settings,
        )
        workspace_dir.mkdir(parents=True, exist_ok=True)
    except (PathSafetyError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to initialize job workspace.",
        ) from exc

    worker_fn = (
        (lambda ctx: run_object_pipeline(ctx, safe_video_path, workspace_dir, settings=settings))
        if mode == ProcessingMode.OBJECT
        else (lambda ctx: run_scene_pipeline(ctx, safe_video_path, workspace_dir, settings=settings))
    )

    record = manager.submit_job(
        processing_mode=mode,
        input_video_ref=f"uploads/{safe_video_path.name}",
        worker_fn=worker_fn,
        project_id=payload.project_id,
        user_id=payload.user_id,
        job_id=job_id,
    )

    return JobSubmissionResponse(
        job_id=record.job_id,
        status=record.status,
        processing_mode=record.processing_mode,
        current_stage=record.current_stage,
        progress=record.progress,
        workspace_ref=f"jobs/{record.job_id}",
        message=(
            "Object mesh reconstruction job queued."
            if mode == ProcessingMode.OBJECT
            else "Scene job queued (COLMAP SfM active; Gaussian Splatting planned for Phase 9)."
        ),
        created_at=record.created_at,
    )


@router.post(
    "/process/object",
    response_model=JobSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def process_object(
    payload: ProcessJobRequest,
    manager: JobManager = Depends(get_job_manager),
) -> JobSubmissionResponse:
    """Validate input video and queue an Object-to-Mesh reconstruction job."""
    return await _enqueue_pipeline_job(ProcessingMode.OBJECT, payload, manager)


@router.post(
    "/process/scene",
    response_model=JobSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def process_scene(
    payload: ProcessJobRequest,
    manager: JobManager = Depends(get_job_manager),
) -> JobSubmissionResponse:
    """Validate input video and queue a Scene-to-Gaussian-Splatting job."""
    return await _enqueue_pipeline_job(ProcessingMode.SCENE, payload, manager)


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job_status(
    job_id: str,
    manager: JobManager = Depends(get_job_manager),
) -> JobStatusResponse:
    """Retrieve current status, stage, progress, and timestamps for a job."""
    _validate_job_id(job_id)
    record = manager.get_job(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )

    return JobStatusResponse(
        job_id=record.job_id,
        project_id=record.project_id,
        user_id=record.user_id,
        processing_mode=record.processing_mode,
        input_video_ref=record.input_video_ref,
        status=record.status,
        current_stage=record.current_stage,
        progress=record.progress,
        created_at=record.created_at,
        started_at=record.started_at,
        completed_at=record.completed_at,
        error_message=record.error_message,
        cancel_requested=record.cancel_requested,
    )


@router.post("/jobs/{job_id}/cancel", response_model=JobCancelResponse)
async def cancel_job(
    job_id: str,
    manager: JobManager = Depends(get_job_manager),
) -> JobCancelResponse:
    """Request cancellation of a queued or running job."""
    _validate_job_id(job_id)
    existing = manager.get_job(job_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found.",
        )

    if existing.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
        return JobCancelResponse(
            job_id=existing.job_id,
            status=existing.status,
            cancel_requested=existing.cancel_requested,
            message=f"Job is already {existing.status.value} and cannot be cancelled.",
        )

    updated = manager.cancel_job(job_id)
    assert updated is not None

    msg = (
        "Queued job cancelled."
        if updated.status == JobStatus.CANCELLED
        else "Cancellation requested for running job; will stop cooperatively between stages."
    )
    return JobCancelResponse(
        job_id=updated.job_id,
        status=updated.status,
        cancel_requested=updated.cancel_requested,
        message=msg,
    )
