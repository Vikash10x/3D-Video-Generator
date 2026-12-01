"""Configuration for the Video2Reality AI Python processing service."""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Set

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    service_name: str = "video2reality-ai-service"
    service_host: str = "0.0.0.0"
    service_port: int = 8000
    debug: bool = True
    log_level: str = "info"

    # Internal service-to-service authentication (loaded from API_SECRET env var)
    api_secret: Optional[str] = None

    # Compute mode — CPU-only by default
    use_gpu: bool = False

    # Storage paths
    upload_dir: Path = Path("../storage/uploads")
    jobs_dir: Path = Path("../storage/jobs")
    output_dir: Path = Path("../storage/outputs")

    # Video validation limits
    max_upload_size_mb: int = Field(default=500, gt=0)
    allowed_video_extensions: str = "mp4,mov,avi,mkv,webm"
    ffprobe_timeout_seconds: int = Field(default=15, gt=0)

    # Frame extraction settings (CPU-first defaults)
    frame_extraction_fps: float = Field(default=2.0, gt=0.0)
    max_frames: int = Field(default=120, gt=0)
    max_frame_dimension: int = Field(default=1280, gt=0)
    frame_image_format: str = "jpg"
    frame_jpeg_quality: int = Field(default=2, ge=1, le=31)
    ffmpeg_timeout_seconds: int = Field(default=120, gt=0)
    max_job_disk_mb: int = Field(default=500, gt=0)

    @field_validator("frame_image_format")
    @classmethod
    def validate_frame_image_format(cls, value: str) -> str:
        normalized = value.strip().lower().lstrip(".")
        if normalized == "jpeg":
            normalized = "jpg"
        if normalized not in {"jpg", "png"}:
            raise ValueError("frame_image_format must be 'jpg' or 'png'")
        return normalized

    # Background job runner (CPU-first: single worker)
    job_max_workers: int = 1

    # Optional backend status callback (disabled by default)
    callback_enabled: bool = False
    callback_url: Optional[str] = None
    callback_secret: Optional[str] = None
    callback_timeout_seconds: float = 5.0

    # Tool binaries
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    colmap_path: str = "colmap"

    # COLMAP CPU-first SfM settings
    colmap_use_gpu: bool = False
    colmap_num_threads: int = Field(default=4, ge=1, le=32)
    colmap_sequential_overlap: int = Field(default=10, ge=1, le=50)
    colmap_single_camera: bool = True
    colmap_camera_model: str = "SIMPLE_RADIAL"
    colmap_timeout_seconds: int = Field(default=600, gt=0)

    @field_validator("colmap_camera_model")
    @classmethod
    def validate_colmap_camera_model(cls, value: str) -> str:
        allowed = {"SIMPLE_PINHOLE", "PINHOLE", "SIMPLE_RADIAL", "RADIAL", "OPENCV"}
        normalized = value.strip().upper()
        if normalized not in allowed:
            raise ValueError(f"colmap_camera_model must be one of {sorted(allowed)}")
        return normalized

    # Open3D Object-to-Mesh settings (CPU-first)
    min_mesh_points: int = Field(default=300, gt=0)
    max_mesh_points: int = Field(default=150000, gt=0)
    mesh_poisson_depth: int = Field(default=7, ge=4, le=10)
    mesh_timeout_seconds: int = Field(default=180, gt=0)
    mesh_min_linearity_ratio: float = Field(default=0.002, gt=0.0)
    mesh_degenerate_flatness_ratio: float = Field(default=0.0005, gt=0.0)
    mesh_acceptable_flatness_ratio: float = Field(default=0.01, gt=0.0)
    mesh_min_voxel_occupancy: int = Field(default=10, gt=0)
    mesh_min_dominant_component_ratio: float = Field(default=0.80, gt=0.0, le=1.0)
    mesh_min_normal_consistency: float = Field(default=0.30, ge=-1.0, le=1.0)

    # CORS
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_extension_set(self) -> Set[str]:
        return {
            f".{ext.strip().lower().lstrip('.')}"
            for ext in self.allowed_video_extensions.split(",")
            if ext.strip()
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
