"""
Scene Mode Pipeline: Camera poses -> Gaussian Splatting reconstruction -> .ply / .splat export.
Kept strictly separate from Object Mode Mesh reconstruction.

Phase 6 Step 4: Executes placeholder stages with cooperative cancellation and
honest logging. Actual FFmpeg frame extraction, COLMAP poses, and Gaussian
Splatting are NOT IMPLEMENTED yet (planned for Phases 7 & 9).
"""

from pathlib import Path
from loguru import logger

from app.schemas import JobStage
from app.services.job_manager import JobContext


def run_scene_pipeline(ctx: JobContext, video_path: Path, workspace_dir: Path) -> None:
    """
    Placeholder Scene Mode worker for Phase 6.
    Validates inputs, reports stages via JobContext, supports cooperative cancellation,
    and does NOT generate fake Gaussian Splat output files.
    """
    if not video_path.is_file():
        raise FileNotFoundError("Input video is missing from upload storage.")
    if not workspace_dir.is_dir():
        raise FileNotFoundError("Job workspace directory is missing.")

    logger.info("[Scene Pipeline] Starting Phase 6 placeholder for job_id={}", ctx.job_id)

    ctx.update_stage(JobStage.VALIDATING, 15)
    ctx.raise_if_cancelled()

    logger.info("[Scene Pipeline] Frame extraction NOT IMPLEMENTED yet (planned Phase 7)")
    ctx.update_stage(JobStage.EXTRACTING_FRAMES, 40)
    ctx.raise_if_cancelled()

    logger.info(
        "[Scene Pipeline] COLMAP + Gaussian Splatting NOT IMPLEMENTED yet (planned Phases 7 & 9)"
    )
    ctx.update_stage(JobStage.RECONSTRUCTING, 70)
    ctx.raise_if_cancelled()

    logger.info(
        "[Scene Pipeline] Splat export skipped — no 3D files generated (Phase 6 placeholder)"
    )
    ctx.update_stage(JobStage.GENERATING_OUTPUT, 90)
