"""Pydantic schemas for AI processing jobs, video inspection, and health responses."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProcessingMode(str, Enum):
    OBJECT = "object"
    SCENE = "scene"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobStage(str, Enum):
    QUEUED = "queued"
    VALIDATING = "validating"
    EXTRACTING_FRAMES = "extracting_frames"
    RECONSTRUCTING = "reconstructing"
    GENERATING_OUTPUT = "generating_output"
    COMPLETED = "completed"


class JobRecord(BaseModel):
    job_id: str
    project_id: Optional[str] = None
    user_id: Optional[str] = None
    processing_mode: ProcessingMode
    input_video_ref: str
    status: JobStatus = JobStatus.QUEUED
    current_stage: JobStage = JobStage.QUEUED
    progress: int = Field(default=0, ge=0, le=100)
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    cancel_requested: bool = False
    output_files: List[Dict[str, Any]] = Field(default_factory=list)


class DependencyStatus(BaseModel):
    status: str
    version: Optional[str] = None
    detail: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    service: str
    python_version: str
    compute_mode: str
    gpu_enabled: bool
    dependencies: Dict[str, DependencyStatus]
    pipelines: Dict[str, str]


class VideoInspectRequest(BaseModel):
    file_path: str = Field(
        ...,
        min_length=1,
        max_length=512,
        description="Relative video path inside configured upload storage (e.g. uploads/video.mp4).",
    )


class AudioStreamInfo(BaseModel):
    codec: str
    sample_rate: Optional[int] = None
    channels: Optional[int] = None


class VideoMetadata(BaseModel):
    codec: str
    width: int
    height: int
    fps: float
    duration_seconds: float
    size_bytes: int
    pixel_format: Optional[str] = None
    audio: Optional[AudioStreamInfo] = None


class VideoInspectResponse(BaseModel):
    valid: bool
    file_ref: str
    metadata: VideoMetadata


class ProcessJobRequest(BaseModel):
    file_path: str = Field(
        ...,
        min_length=1,
        max_length=512,
        description="Relative video path inside configured upload storage (e.g. uploads/video.mp4).",
    )
    project_id: Optional[str] = Field(default=None, max_length=128)
    user_id: Optional[str] = Field(default=None, max_length=128)


class JobSubmissionResponse(BaseModel):
    job_id: str
    status: JobStatus
    processing_mode: ProcessingMode
    current_stage: JobStage
    progress: int = Field(ge=0, le=100)
    workspace_ref: str
    message: str
    created_at: datetime


class JobStatusResponse(BaseModel):
    job_id: str
    project_id: Optional[str] = None
    user_id: Optional[str] = None
    processing_mode: ProcessingMode
    input_video_ref: str
    status: JobStatus
    current_stage: JobStage
    progress: int = Field(ge=0, le=100)
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    cancel_requested: bool


class JobCancelResponse(BaseModel):
    job_id: str
    status: JobStatus
    cancel_requested: bool
    message: str
