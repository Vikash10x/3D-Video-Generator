"""
Object Mode Pipeline: Dense point cloud -> Open3D mesh reconstruction -> GLB/OBJ/PLY export.
Kept strictly separate from Scene Mode Gaussian Splatting.

Phase 6 Step 4: Executes placeholder stages with cooperative cancellation and
honest logging. Actual FFmpeg frame extraction, COLMAP SfM, and Open3D mesh
reconstruction are NOT IMPLEMENTED yet (planned for Phases 7-8).
"""

from pathlib import Path
from loguru import logger

from app.schemas import JobStage
from app.services.job_manager import JobContext


def run_object_pipeline(ctx: JobContext, video_path: Path, workspace_dir: Path) -> None:
    """
    Placeholder Object Mode worker for Phase 6.
    Validates inputs, reports stages via JobContext, supports cooperative cancellation,
    and does NOT generate fake 3D output files.
    """
    if not video_path.is_file():
        raise FileNotFoundError("Input video is missing from upload storage.")
    if not workspace_dir.is_dir():
        raise FileNotFoundError("Job workspace directory is missing.")

    logger.info("[Object Pipeline] Starting Phase 6 placeholder for job_id={}", ctx.job_id)

    ctx.update_stage(JobStage.VALIDATING, 15)
    ctx.raise_if_cancelled()

    logger.info("[Object Pipeline] Frame extraction NOT IMPLEMENTED yet (planned Phase 7)")
    ctx.update_stage(JobStage.EXTRACTING_FRAMES, 40)
    ctx.raise_if_cancelled()

    logger.info(
        "[Object Pipeline] COLMAP + Open3D mesh reconstruction NOT IMPLEMENTED yet (planned Phases 7-8)"
    )
    ctx.update_stage(JobStage.RECONSTRUCTING, 70)
    ctx.raise_if_cancelled()

    logger.info(
        "[Object Pipeline] Mesh export skipped — no 3D files generated (Phase 6 placeholder)"
    )
    ctx.update_stage(JobStage.GENERATING_OUTPUT, 90)
