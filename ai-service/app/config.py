"""Configuration for the Video2Reality AI Python processing service."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    service_name: str = "video2reality-ai-service"
    service_host: str = "0.0.0.0"
    service_port: int = 8000
    debug: bool = True
    log_level: str = "info"

    # Compute mode — CPU-only by default
    use_gpu: bool = False

    # Storage paths
    upload_dir: Path = Path("../storage/uploads")
    jobs_dir: Path = Path("../storage/jobs")
    output_dir: Path = Path("../storage/outputs")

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
