"""
CPU-only COLMAP Structure-from-Motion (SfM) runner.
Executes database_creator -> feature_extractor -> sequential_matcher -> mapper
inside an isolated job workspace: jobs/{job_id}/colmap/.
"""

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import struct
import subprocess
import threading
import time
from typing import List, Optional, Tuple

from loguru import logger

from app.config import Settings, get_settings
from app.schemas import JobStage
from app.services.job_manager import JobCancelledError, JobContext

COLMAP_CAMERA_MODELS = {
    0: ("SIMPLE_PINHOLE", 3),
    1: ("PINHOLE", 4),
    2: ("SIMPLE_RADIAL", 4),
    3: ("RADIAL", 5),
    4: ("OPENCV", 8),
    5: ("OPENCV_FISHEYE", 8),
    6: ("FULL_OPENCV", 12),
    7: ("FOV", 5),
    8: ("SIMPLE_RADIAL_FISHEYE", 4),
    9: ("RADIAL_FISHEYE", 5),
    10: ("THIN_PRISM_FISHEYE", 12),
}

MAX_CAMERAS = 10_000
MAX_IMAGES = 100_000
MAX_IMAGE_NAME_BYTES = 1024
MAX_POINTS2D_PER_IMAGE = 5_000_000
MAX_POINTS3D = 50_000_000
MAX_TRACK_LENGTH = 100_000


class ColmapError(Exception):
    """Raised when COLMAP fails, times out, or produces no valid sparse model."""


@dataclass(frozen=True)
class ColmapResult:
    colmap_dir: Path
    sparse_dir: Path
    model_dir: Path
    input_frame_count: int
    registered_images: int
    points3d_count: int
    camera_count: int
    camera_model: str
    reconstruction_ref: str


def resolve_colmap_executable(colmap_path: str) -> str:
    """Verify that the configured COLMAP executable exists and return its path."""
    candidate = Path(colmap_path)
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(colmap_path)
    if found:
        return found
    raise ColmapError("COLMAP executable was not found on the system.")


def build_database_creator_cmd(colmap_bin: str, database_path: Path) -> List[str]:
    return [
        colmap_bin,
        "database_creator",
        "--database_path",
        str(database_path),
    ]


def build_feature_extractor_cmd(
    colmap_bin: str,
    database_path: Path,
    frames_dir: Path,
    settings: Settings,
) -> List[str]:
    return [
        colmap_bin,
        "feature_extractor",
        "--database_path",
        str(database_path),
        "--image_path",
        str(frames_dir),
        "--ImageReader.camera_model",
        settings.colmap_camera_model,
        "--ImageReader.single_camera",
        "1" if settings.colmap_single_camera else "0",
        "--FeatureExtraction.use_gpu",
        "0",
        "--FeatureExtraction.num_threads",
        str(settings.colmap_num_threads),
        "--FeatureExtraction.max_image_size",
        str(settings.max_frame_dimension),
    ]


def build_sequential_matcher_cmd(
    colmap_bin: str,
    database_path: Path,
    settings: Settings,
) -> List[str]:
    return [
        colmap_bin,
        "sequential_matcher",
        "--database_path",
        str(database_path),
        "--FeatureMatching.use_gpu",
        "0",
        "--FeatureMatching.num_threads",
        str(settings.colmap_num_threads),
        "--SequentialMatching.overlap",
        str(settings.colmap_sequential_overlap),
        "--SequentialMatching.num_threads",
        str(settings.colmap_num_threads),
    ]


def build_mapper_cmd(
    colmap_bin: str,
    database_path: Path,
    frames_dir: Path,
    sparse_dir: Path,
    settings: Settings,
) -> List[str]:
    return [
        colmap_bin,
        "mapper",
        "--database_path",
        str(database_path),
        "--image_path",
        str(frames_dir),
        "--output_path",
        str(sparse_dir),
        "--Mapper.num_threads",
        str(settings.colmap_num_threads),
    ]


def _terminate_process(proc: subprocess.Popen) -> None:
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


def _cleanup_colmap_dir(colmap_dir: Path, workspace_dir: Path) -> None:
    """Safely remove only the current job's colmap working directory."""
    resolved_ws = workspace_dir.resolve(strict=False)
    resolved_colmap = colmap_dir.resolve(strict=False)
    if resolved_colmap.is_relative_to(resolved_ws) and resolved_colmap != resolved_ws:
        shutil.rmtree(resolved_colmap, ignore_errors=True)


def _dir_size_bytes(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


def _run_colmap_step(
    cmd: List[str],
    step_name: str,
    colmap_dir: Path,
    workspace_dir: Path,
    settings: Settings,
    ctx: Optional[JobContext],
    deadline: float,
) -> None:
    """Execute a single COLMAP CLI command safely with cancellation, timeout, and disk checks."""
    max_bytes = settings.max_job_disk_mb * 1024 * 1024
    stderr_lines: deque[str] = deque(maxlen=40)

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
        _cleanup_colmap_dir(colmap_dir, workspace_dir)
        raise ColmapError("COLMAP executable was not found on the system.") from exc

    stderr_thread = threading.Thread(target=_drain_stderr, args=(proc.stderr,), daemon=True)
    stderr_thread.start()

    try:
        while proc.poll() is None:
            if ctx is not None and ctx.is_cancelled():
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_colmap_dir(colmap_dir, workspace_dir)
                raise JobCancelledError(f"COLMAP {step_name} cancelled by request.")

            if time.monotonic() > deadline:
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_colmap_dir(colmap_dir, workspace_dir)
                raise ColmapError(
                    f"COLMAP timed out during {step_name} after {settings.colmap_timeout_seconds}s."
                )

            if _dir_size_bytes(workspace_dir) > max_bytes:
                _terminate_process(proc)
                stderr_thread.join(timeout=1.0)
                _cleanup_colmap_dir(colmap_dir, workspace_dir)
                raise ColmapError(
                    f"Job workspace exceeded disk limit ({settings.max_job_disk_mb} MB) during {step_name}."
                )

            time.sleep(0.15)

        stderr_thread.join(timeout=2.0)

        if ctx is not None and ctx.is_cancelled():
            _cleanup_colmap_dir(colmap_dir, workspace_dir)
            raise JobCancelledError(f"COLMAP {step_name} cancelled by request.")

        if proc.returncode != 0:
            _cleanup_colmap_dir(colmap_dir, workspace_dir)
            logger.warning("COLMAP {} failed with exit code {}", step_name, proc.returncode)
            raise ColmapError(
                f"COLMAP {step_name} failed (exit code {proc.returncode})."
            )
    except (JobCancelledError, ColmapError):
        raise
    except Exception as exc:
        _terminate_process(proc)
        stderr_thread.join(timeout=1.0)
        _cleanup_colmap_dir(colmap_dir, workspace_dir)
        raise ColmapError(f"Unexpected COLMAP error during {step_name}: {type(exc).__name__}") from exc


def _validate_and_read_cameras_bin(cameras_bin: Path) -> Tuple[int, str]:
    file_size = cameras_bin.stat().st_size
    if file_size < 8:
        raise ColmapError("Invalid or truncated COLMAP cameras.bin header.")

    first_model_name = "unknown"
    with cameras_bin.open("rb") as fh:
        cam_count = struct.unpack("<Q", fh.read(8))[0]
        if cam_count > MAX_CAMERAS:
            raise ColmapError(f"Unreasonable camera count in cameras.bin: {cam_count}")
        if cam_count == 0:
            if file_size != 8:
                raise ColmapError("Malformed trailing data in empty cameras.bin.")
            return 0, "unknown"

        for idx in range(cam_count):
            cam_hdr = fh.read(24)
            if len(cam_hdr) < 24:
                raise ColmapError(f"Truncated camera record at index {idx} in cameras.bin.")
            _cam_id, model_id, width, height = struct.unpack("<iiQQ", cam_hdr)
            if model_id not in COLMAP_CAMERA_MODELS:
                raise ColmapError(f"Unknown or malformed COLMAP camera model ID: {model_id}")
            if width == 0 or height == 0:
                raise ColmapError(f"Invalid zero camera dimensions in cameras.bin at index {idx}.")

            model_name, num_params = COLMAP_CAMERA_MODELS[model_id]
            if idx == 0:
                first_model_name = model_name

            param_bytes = num_params * 8
            params = fh.read(param_bytes)
            if len(params) < param_bytes:
                raise ColmapError(f"Truncated camera parameters at index {idx} in cameras.bin.")

        if fh.tell() != file_size:
            raise ColmapError("Trailing or incomplete bytes at end of cameras.bin.")

    return cam_count, first_model_name


def _validate_and_read_images_bin(images_bin: Path) -> int:
    file_size = images_bin.stat().st_size
    if file_size < 8:
        raise ColmapError("Invalid or truncated COLMAP images.bin header.")

    with images_bin.open("rb") as fh:
        reg_images = struct.unpack("<Q", fh.read(8))[0]
        if reg_images > MAX_IMAGES:
            raise ColmapError(f"Unreasonable image count in images.bin: {reg_images}")

        for idx in range(reg_images):
            pose_hdr = fh.read(64)
            if len(pose_hdr) < 64:
                raise ColmapError(f"Truncated image pose record at index {idx} in images.bin.")

            # Read null-terminated image name with bounded length
            name_bytes = bytearray()
            while True:
                ch = fh.read(1)
                if not ch:
                    raise ColmapError(f"Truncated image name at index {idx} in images.bin.")
                if ch == b"\x00":
                    break
                name_bytes.extend(ch)
                if len(name_bytes) > MAX_IMAGE_NAME_BYTES:
                    raise ColmapError(f"Oversized image name at index {idx} in images.bin.")

            if not name_bytes:
                raise ColmapError(f"Empty image name at index {idx} in images.bin.")

            pts2d_hdr = fh.read(8)
            if len(pts2d_hdr) < 8:
                raise ColmapError(f"Truncated points2D count at index {idx} in images.bin.")
            num_points2d = struct.unpack("<Q", pts2d_hdr)[0]
            if num_points2d > MAX_POINTS2D_PER_IMAGE:
                raise ColmapError(f"Unreasonable points2D count at index {idx} in images.bin.")

            obs_bytes = num_points2d * 24
            if fh.tell() + obs_bytes > file_size:
                raise ColmapError(f"Truncated 2D observations array at index {idx} in images.bin.")
            fh.seek(obs_bytes, os.SEEK_CUR)

        if fh.tell() != file_size:
            raise ColmapError("Trailing or incomplete bytes at end of images.bin.")

    return reg_images


def _validate_and_read_points3d_bin(points_bin: Path) -> int:
    file_size = points_bin.stat().st_size
    if file_size < 8:
        raise ColmapError("Invalid or truncated COLMAP points3D.bin header.")

    with points_bin.open("rb") as fh:
        pts_count = struct.unpack("<Q", fh.read(8))[0]
        if pts_count > MAX_POINTS3D:
            raise ColmapError(f"Unreasonable points3D count in points3D.bin: {pts_count}")

        for idx in range(pts_count):
            pt_hdr = fh.read(43)
            if len(pt_hdr) < 43:
                raise ColmapError(f"Truncated point3D record at index {idx} in points3D.bin.")

            track_hdr = fh.read(8)
            if len(track_hdr) < 8:
                raise ColmapError(f"Truncated track length at index {idx} in points3D.bin.")
            track_len = struct.unpack("<Q", track_hdr)[0]
            if track_len > MAX_TRACK_LENGTH:
                raise ColmapError(f"Unreasonable track length at index {idx} in points3D.bin.")

            track_bytes = track_len * 8
            if fh.tell() + track_bytes > file_size:
                raise ColmapError(f"Truncated track array at index {idx} in points3D.bin.")
            fh.seek(track_bytes, os.SEEK_CUR)

        if fh.tell() != file_size:
            raise ColmapError("Trailing or incomplete bytes at end of points3D.bin.")

    return pts_count


def parse_sparse_reconstruction(sparse_dir: Path) -> Tuple[Path, int, int, int, str]:
    """
    Validate generated COLMAP sparse reconstruction and select the largest valid submodel.
    Returns (model_dir, camera_count, registered_images, points3d_count, camera_model).
    """
    if not sparse_dir.is_dir():
        raise ColmapError("COLMAP sparse output directory was not created.")

    submodels = sorted(p for p in sparse_dir.iterdir() if p.is_dir())
    best: Optional[Tuple[Path, int, int, int, str]] = None

    for model_dir in submodels:
        cameras_bin = model_dir / "cameras.bin"
        images_bin = model_dir / "images.bin"
        points_bin = model_dir / "points3D.bin"

        if not (cameras_bin.is_file() and images_bin.is_file() and points_bin.is_file()):
            continue

        cam_count, cam_model = _validate_and_read_cameras_bin(cameras_bin)
        reg_images = _validate_and_read_images_bin(images_bin)
        pts_count = _validate_and_read_points3d_bin(points_bin)

        if cam_count > 0 and reg_images >= 2 and pts_count > 0:
            if best is None or reg_images > best[2]:
                best = (model_dir, cam_count, reg_images, pts_count, cam_model)

    if best is None:
        raise ColmapError(
            "COLMAP produced no valid sparse reconstruction (insufficient overlap or features)."
        )
    return best


def run_colmap_sfm(
    frames_dir: Path,
    workspace_dir: Path,
    ctx: Optional[JobContext] = None,
    settings: Optional[Settings] = None,
) -> ColmapResult:
    """
    Run CPU-only COLMAP Structure-from-Motion inside `workspace_dir/colmap/`.
    """
    if settings is None:
        settings = get_settings()

    resolved_jobs = settings.jobs_dir.resolve(strict=False)
    if workspace_dir.is_symlink() or frames_dir.is_symlink():
        raise ColmapError("Symlink paths are not allowed for COLMAP.")

    resolved_ws = workspace_dir.resolve(strict=False)
    if not resolved_ws.is_relative_to(resolved_jobs) or resolved_ws == resolved_jobs:
        raise ColmapError("Job workspace is outside allowed jobs storage.")
    if not resolved_ws.is_dir():
        raise ColmapError("Job workspace directory does not exist.")

    resolved_frames = frames_dir.resolve(strict=False)
    if not resolved_frames.is_relative_to(resolved_ws):
        raise ColmapError("Frames directory must reside inside the current job workspace.")
    if not resolved_frames.is_dir():
        raise ColmapError("Extracted frames directory does not exist.")

    image_files = [
        p for p in resolved_frames.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    ]
    if len(image_files) < 2:
        raise ColmapError("At least 2 extracted frames are required for COLMAP SfM.")

    colmap_bin = resolve_colmap_executable(settings.colmap_path)

    colmap_dir = resolved_ws / "colmap"
    sparse_dir = colmap_dir / "sparse"
    database_path = colmap_dir / "database.db"
    colmap_dir.mkdir(parents=True, exist_ok=True)
    sparse_dir.mkdir(parents=True, exist_ok=True)

    deadline = time.monotonic() + settings.colmap_timeout_seconds

    try:
        if ctx is not None:
            ctx.raise_if_cancelled()

        logger.info("[COLMAP] Creating database for workspace={}", resolved_ws.name)
        _run_colmap_step(
            build_database_creator_cmd(colmap_bin, database_path),
            "database_creator",
            colmap_dir,
            resolved_ws,
            settings,
            ctx,
            deadline,
        )
        if ctx is not None:
            ctx.update_stage(JobStage.RECONSTRUCTING, 60)

        logger.info(
            "[COLMAP] Running CPU feature extraction (threads={}) for workspace={}",
            settings.colmap_num_threads,
            resolved_ws.name,
        )
        _run_colmap_step(
            build_feature_extractor_cmd(colmap_bin, database_path, resolved_frames, settings),
            "feature_extractor",
            colmap_dir,
            resolved_ws,
            settings,
            ctx,
            deadline,
        )
        if ctx is not None:
            ctx.update_stage(JobStage.RECONSTRUCTING, 68)

        logger.info(
            "[COLMAP] Running CPU sequential matching (overlap={}) for workspace={}",
            settings.colmap_sequential_overlap,
            resolved_ws.name,
        )
        _run_colmap_step(
            build_sequential_matcher_cmd(colmap_bin, database_path, settings),
            "sequential_matcher",
            colmap_dir,
            resolved_ws,
            settings,
            ctx,
            deadline,
        )
        if ctx is not None:
            ctx.update_stage(JobStage.RECONSTRUCTING, 76)

        logger.info("[COLMAP] Running sparse mapper for workspace={}", resolved_ws.name)
        _run_colmap_step(
            build_mapper_cmd(colmap_bin, database_path, resolved_frames, sparse_dir, settings),
            "mapper",
            colmap_dir,
            resolved_ws,
            settings,
            ctx,
            deadline,
        )
        if ctx is not None:
            ctx.update_stage(JobStage.RECONSTRUCTING, 85)

        model_dir, cam_count, reg_images, pts_count, cam_model = parse_sparse_reconstruction(
            sparse_dir
        )
    except (JobCancelledError, ColmapError):
        _cleanup_colmap_dir(colmap_dir, resolved_ws)
        raise

    logger.info(
        "[COLMAP] Sparse SfM complete for workspace={}: registered={}/{} points3D={} model={}",
        resolved_ws.name,
        reg_images,
        len(image_files),
        pts_count,
        cam_model,
    )

    return ColmapResult(
        colmap_dir=colmap_dir,
        sparse_dir=sparse_dir,
        model_dir=model_dir,
        input_frame_count=len(image_files),
        registered_images=reg_images,
        points3d_count=pts_count,
        camera_count=cam_count,
        camera_model=cam_model,
        reconstruction_ref=f"jobs/{resolved_ws.name}/colmap/sparse/{model_dir.name}",
    )
