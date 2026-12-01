"""
Safe CPU-first FFmpeg video frame extraction into isolated per-job workspaces.
"""

from collections import deque
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import List, Optional

from loguru import logger

from app.config import Settings, get_settings
from app.schemas import JobStage
from app.services.job_manager import JobCancelledError, JobContext


class FrameExtractionError(Exception):
    """Raised when FFmpeg frame extraction fails, times out, or violates limits."""


@dataclass(frozen=True)
class FrameExtractionResult:
    frames_dir: Path
    frame_count: int
    image_format: str
    total_size_bytes: int
    frame_files: List[str]


def build_ffmpeg_extract_command(
    video_path: Path,
    output_pattern: Path,
    settings: Settings,
) -> List[str]:
    """
    Build a safe FFmpeg argument list for sequential frame extraction.
    Enforces FPS sampling, max frame count, aspect-ratio-preserving scaling
    for both landscape and portrait videos without upscaling, and even dimensions.
    """
    max_dim = settings.max_frame_dimension
    vf_filter = (
        f"fps={settings.frame_extraction_fps},"
        f"scale=w='min({max_dim},iw)':h='min({max_dim},ih)'"
        f":force_original_aspect_ratio=decrease:force_divisible_by=2"
    )

    cmd = [
        settings.ffmpeg_path,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video_path),
        "-vf",
        vf_filter,
        "-frames:v",
        str(settings.max_frames),
    ]

    if settings.frame_image_format == "jpg":
        cmd.extend(["-q:v", str(settings.frame_jpeg_quality)])

    cmd.append(str(output_pattern))
    return cmd


def _terminate_process(proc: subprocess.Popen) -> None:
    """Gracefully terminate a subprocess, force-killing on timeout, and reap it."""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    except OSError:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def _cleanup_frames_dir(frames_dir: Path, workspace_dir: Path) -> None:
    """Safely remove only the current job's partial frames directory."""
    resolved_ws = workspace_dir.resolve(strict=False)
    resolved_frames = frames_dir.resolve(strict=False)
    if resolved_frames.is_relative_to(resolved_ws) and resolved_frames != resolved_ws:
        shutil.rmtree(resolved_frames, ignore_errors=True)


def _measure_frames_dir(frames_dir: Path, ext: str) -> tuple[int, int, List[str]]:
    """Return (frame_count, total_bytes, sorted_filenames) for extracted frames."""
    if not frames_dir.exists():
        return 0, 0, []
    files = sorted(p for p in frames_dir.iterdir() if p.is_file() and p.suffix.lower() == f".{ext}")
    total_bytes = sum(p.stat().st_size for p in files)
    return len(files), total_bytes, [p.name for p in files]


def extract_frames(
    video_path: Path,
    workspace_dir: Path,
    ctx: Optional[JobContext] = None,
    settings: Optional[Settings] = None,
    progress_start: int = 20,
    progress_end: int = 55,
) -> FrameExtractionResult:
    """
    Extract video frames sequentially to disk inside `workspace_dir/frames/`.
    Enforces path containment, timeout, disk usage limits, and cooperative cancellation.
    """
    if settings is None:
        settings = get_settings()

    # Validate input video path safely
    resolved_uploads = settings.upload_dir.resolve(strict=False)
    if video_path.is_symlink():
        raise FrameExtractionError("Symlink input video paths are not allowed.")
    resolved_video = video_path.resolve(strict=False)
    if not resolved_video.is_relative_to(resolved_uploads) or resolved_video == resolved_uploads:
        raise FrameExtractionError("Input video path is outside allowed upload storage.")
    if not resolved_video.is_file():
        raise FrameExtractionError("Input video file does not exist.")

    # Validate isolated job workspace path safely
    resolved_jobs = settings.jobs_dir.resolve(strict=False)
    if workspace_dir.is_symlink():
        raise FrameExtractionError("Symlink job workspaces are not allowed.")
    resolved_ws = workspace_dir.resolve(strict=False)
    if not resolved_ws.is_relative_to(resolved_jobs) or resolved_ws == resolved_jobs:
        raise FrameExtractionError("Job workspace is outside allowed jobs storage.")
    if not resolved_ws.is_dir():
        raise FrameExtractionError("Job workspace directory does not exist.")

    frames_dir = resolved_ws / "frames"
    if frames_dir.is_symlink():
        raise FrameExtractionError("Symlink frames directory is not allowed.")
    frames_dir.mkdir(parents=True, exist_ok=True)

    ext = settings.frame_image_format
    output_pattern = frames_dir / f"frame_%05d.{ext}"
    cmd = build_ffmpeg_extract_command(resolved_video, output_pattern, settings)

    max_bytes = settings.max_job_disk_mb * 1024 * 1024
    last_reported_progress = progress_start

    if ctx is not None:
        ctx.raise_if_cancelled()
        ctx.update_stage(JobStage.EXTRACTING_FRAMES, progress_start)

    stderr_lines: deque[str] = deque(maxlen=50)

    def _drain_stderr(pipe) -> None:
        try:
            for line in iter(pipe.readline, ""):
                cleaned = line.strip()
                if cleaned:
                    stderr_lines.append(cleaned)
        finally:
            pipe.close()

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        _cleanup_frames_dir(frames_dir, resolved_ws)
        raise FrameExtractionError("FFmpeg executable was not found on the system.") from exc

    stderr_thread = threading.Thread(target=_drain_stderr, args=(proc.stderr,), daemon=True)
    stderr_thread.start()

    start_time = time.monotonic()

    try:
        while proc.poll() is None:
            if ctx is not None and ctx.is_cancelled():
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_frames_dir(frames_dir, resolved_ws)
                raise JobCancelledError("Frame extraction cancelled by request.")

            if time.monotonic() - start_time > settings.ffmpeg_timeout_seconds:
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_frames_dir(frames_dir, resolved_ws)
                raise FrameExtractionError(
                    f"FFmpeg frame extraction timed out after {settings.ffmpeg_timeout_seconds}s."
                )

            frame_count, total_bytes, _ = _measure_frames_dir(frames_dir, ext)
            if total_bytes > max_bytes:
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_frames_dir(frames_dir, resolved_ws)
                raise FrameExtractionError(
                    f"Extracted frames exceeded job disk limit ({settings.max_job_disk_mb} MB)."
                )

            if ctx is not None and frame_count > 0:
                span = max(0, progress_end - progress_start)
                ratio = min(1.0, frame_count / max(1, settings.max_frames))
                computed = progress_start + int(ratio * span)
                if computed > last_reported_progress:
                    ctx.update_stage(JobStage.EXTRACTING_FRAMES, computed)
                    last_reported_progress = computed

            time.sleep(0.1)

        stderr_thread.join(timeout=2.0)

        if ctx is not None and ctx.is_cancelled():
            _cleanup_frames_dir(frames_dir, resolved_ws)
            raise JobCancelledError("Frame extraction cancelled by request.")

        if proc.returncode != 0:
            _cleanup_frames_dir(frames_dir, resolved_ws)
            logger.warning("FFmpeg extraction failed with exit code {}", proc.returncode)
            raise FrameExtractionError(
                f"FFmpeg frame extraction failed (exit code {proc.returncode})."
            )

        frame_count, total_bytes, frame_files = _measure_frames_dir(frames_dir, ext)
        if total_bytes > max_bytes:
            _cleanup_frames_dir(frames_dir, resolved_ws)
            raise FrameExtractionError(
                f"Extracted frames exceeded job disk limit ({settings.max_job_disk_mb} MB)."
            )

        if frame_count == 0:
            _cleanup_frames_dir(frames_dir, resolved_ws)
            raise FrameExtractionError("FFmpeg produced zero frames from the input video.")

        if ctx is not None and progress_end > last_reported_progress:
            ctx.update_stage(JobStage.EXTRACTING_FRAMES, progress_end)

        logger.info(
            "Extracted {} {} frames ({} bytes) for workspace={}",
            frame_count,
            ext,
            total_bytes,
            resolved_ws.name,
        )

        return FrameExtractionResult(
            frames_dir=frames_dir,
            frame_count=frame_count,
            image_format=ext,
            total_size_bytes=total_bytes,
            frame_files=frame_files,
        )
    except JobCancelledError:
        raise
    except FrameExtractionError:
        raise
    except Exception as exc:
        _terminate_process(proc)
        stderr_thread.join(timeout=1.0)
        _cleanup_frames_dir(frames_dir, resolved_ws)
        raise FrameExtractionError(f"Unexpected frame extraction error: {type(exc).__name__}") from exc
