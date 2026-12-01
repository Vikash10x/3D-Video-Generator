"""Asynchronous FFprobe video metadata extraction and validation."""

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger

from app.config import Settings, get_settings
from app.schemas import AudioStreamInfo, VideoMetadata


class VideoValidationError(Exception):
    """Raised when a video file fails validation or FFprobe inspection."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _parse_fps(rate_str: Optional[str]) -> float:
    """Parse FFprobe rational frame rate strings like '30/1' or '30000/1001'."""
    if not rate_str:
        return 0.0
    try:
        if "/" in rate_str:
            num_s, den_s = rate_str.split("/", 1)
            num = float(num_s)
            den = float(den_s)
            if den <= 0:
                return 0.0
            return round(num / den, 3)
        return round(float(rate_str), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _parse_positive_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        parsed = float(value)
        return parsed if parsed > 0 else None
    except (TypeError, ValueError):
        return None


async def run_ffprobe_async(
    file_path: Path,
    settings: Settings,
) -> Dict[str, Any]:
    """
    Execute ffprobe asynchronously without shell=True and return parsed JSON output.
    """
    cmd = [
        settings.ffprobe_path,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise VideoValidationError(
            "FFprobe executable was not found on the system.",
            status_code=503,
        ) from exc

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=settings.ffprobe_timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        proc.kill()
        await proc.communicate()
        raise VideoValidationError(
            f"FFprobe timed out after {settings.ffprobe_timeout_seconds}s.",
            status_code=504,
        ) from exc

    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()

    if proc.returncode != 0:
        logger.warning("FFprobe returned non-zero exit {}: {}", proc.returncode, stderr_text[:200])
        raise VideoValidationError(
            "Video file is corrupted or unreadable by FFprobe.",
            status_code=422,
        )

    try:
        data = json.loads(stdout_bytes.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        logger.warning("Malformed FFprobe JSON output: {}", str(exc))
        raise VideoValidationError(
            "Malformed metadata output from FFprobe.",
            status_code=502,
        ) from exc

    if not isinstance(data, dict):
        raise VideoValidationError(
            "Unexpected FFprobe metadata structure.",
            status_code=502,
        )

    return data


async def probe_and_validate_video(
    file_path: Path,
    settings: Optional[Settings] = None,
) -> VideoMetadata:
    """
    Validate file existence, extension, size, and extract FFprobe video metadata.
    """
    if settings is None:
        settings = get_settings()

    if file_path.is_symlink():
        raise VideoValidationError("Symlinks are not allowed.", status_code=400)

    if not file_path.exists():
        raise VideoValidationError("Video file not found in storage.", status_code=404)

    if not file_path.is_file():
        raise VideoValidationError("Target path is not a regular file.", status_code=400)

    ext = file_path.suffix.lower()
    if ext not in settings.allowed_extension_set:
        allowed = ", ".join(sorted(e.lstrip(".").upper() for e in settings.allowed_extension_set))
        raise VideoValidationError(
            f"Unsupported video extension '{ext or 'none'}'. Allowed: {allowed}.",
            status_code=400,
        )

    size_bytes = file_path.stat().st_size
    if size_bytes <= 0:
        raise VideoValidationError("Video file is empty (0 bytes).", status_code=400)

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise VideoValidationError(
            f"Video file exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
            status_code=413,
        )

    probe_data = await run_ffprobe_async(file_path, settings)
    streams = probe_data.get("streams")
    if not isinstance(streams, list):
        raise VideoValidationError("FFprobe output missing streams list.", status_code=422)

    video_stream = next(
        (s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"),
        None,
    )
    if video_stream is None:
        raise VideoValidationError("File does not contain a valid video stream.", status_code=422)

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise VideoValidationError("Video stream has invalid dimensions.", status_code=422)

    fmt_section = probe_data.get("format") if isinstance(probe_data.get("format"), dict) else {}
    duration = _parse_positive_float(video_stream.get("duration")) or _parse_positive_float(
        fmt_section.get("duration")
    )
    if duration is None:
        raise VideoValidationError("Video duration must be positive and valid.", status_code=422)

    fps = _parse_fps(video_stream.get("avg_frame_rate")) or _parse_fps(
        video_stream.get("r_frame_rate")
    )

    audio_stream = next(
        (s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"),
        None,
    )
    audio_info: Optional[AudioStreamInfo] = None
    if audio_stream is not None:
        sr_raw = audio_stream.get("sample_rate")
        ch_raw = audio_stream.get("channels")
        audio_info = AudioStreamInfo(
            codec=str(audio_stream.get("codec_name") or "unknown"),
            sample_rate=int(sr_raw) if sr_raw and str(sr_raw).isdigit() else None,
            channels=int(ch_raw) if isinstance(ch_raw, int) else None,
        )

    return VideoMetadata(
        codec=str(video_stream.get("codec_name") or "unknown"),
        width=width,
        height=height,
        fps=fps,
        duration_seconds=round(duration, 3),
        size_bytes=size_bytes,
        pixel_format=str(video_stream.get("pix_fmt")) if video_stream.get("pix_fmt") else None,
        audio=audio_info,
    )
