"""Configuration for the Video2Reality AI Python processing service."""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Set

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
    max_upload_size_mb: int = 500
    allowed_video_extensions: str = "mp4,mov,avi,mkv,webm"
    ffprobe_timeout_seconds: int = 15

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
