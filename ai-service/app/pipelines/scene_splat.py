"""
Scene Mode Pipeline: FFmpeg frames -> COLMAP poses -> Gaussian Splatting -> .ply / .splat export.
Kept strictly separate from Object Mode Mesh reconstruction.

Phase 7 Step 3: Runs real FFmpeg frame extraction and CPU-only COLMAP SfM.
Gaussian Splatting is NOT IMPLEMENTED yet (planned Phase 9).
"""

from pathlib import Path
from typing import Optional
from loguru import logger

from app.config import Settings, get_settings
from app.pipelines.colmap_runner import run_colmap_sfm
from app.pipelines.video_frames import extract_frames
from app.schemas import JobStage
from app.services.job_manager import JobContext


def run_scene_pipeline(
    ctx: JobContext,
    video_path: Path,
    workspace_dir: Path,
    settings: Optional[Settings] = None,
) -> dict:
    """
    Scene Mode worker: extracts frames (FFmpeg) and estimates camera poses (COLMAP CPU SfM).
    Gaussian Splatting is NOT IMPLEMENTED yet; no fake .ply/.splat assets are created.
    """
    if settings is None:
        settings = get_settings()

    if not video_path.is_file():
        raise FileNotFoundError("Input video is missing from upload storage.")
    if not workspace_dir.is_dir():
        raise FileNotFoundError("Job workspace directory is missing.")

    logger.info("[Scene Pipeline] Starting job_id={}", ctx.job_id)

    ctx.update_stage(JobStage.VALIDATING, 15)
    ctx.raise_if_cancelled()

    extraction = extract_frames(
        video_path=video_path,
        workspace_dir=workspace_dir,
        ctx=ctx,
        settings=settings,
        progress_start=20,
        progress_end=55,
    )
    ctx.raise_if_cancelled()

    sfm = run_colmap_sfm(
        frames_dir=extraction.frames_dir,
        workspace_dir=workspace_dir,
        ctx=ctx,
        settings=settings,
    )
    ctx.raise_if_cancelled()

    logger.info(
        "[Scene Pipeline] COLMAP SfM complete (registered={}/{}, points3D={}); "
        "Gaussian Splatting NOT IMPLEMENTED yet (planned Phase 9)",
        sfm.registered_images,
        sfm.input_frame_count,
        sfm.points3d_count,
    )
    ctx.update_stage(JobStage.GENERATING_OUTPUT, 90)

    return {
        "mode": "scene",
        "frame_count": extraction.frame_count,
        "image_format": extraction.image_format,
        "sfm_completed": True,
        "splat_completed": False,
        "registered_images": sfm.registered_images,
        "points3d_count": sfm.points3d_count,
        "camera_model": sfm.camera_model,
        "sparse_ref": sfm.reconstruction_ref,
        "note": "COLMAP SfM pose estimation succeeded; Gaussian Splatting is NOT IMPLEMENTED yet (Phase 9).",
    }
