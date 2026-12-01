"""Video inspection and metadata validation endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.config import get_settings
from app.schemas import VideoInspectRequest, VideoInspectResponse
from app.services.video_probe import VideoValidationError, probe_and_validate_video
from app.utils.internal_auth import require_internal_service_auth
from app.utils.path_safety import PathSafetyError, resolve_safe_storage_path

router = APIRouter(
    prefix="/videos",
    tags=["Videos"],
    dependencies=[Depends(require_internal_service_auth)],
)


@router.post("/inspect", response_model=VideoInspectResponse)
async def inspect_video(payload: VideoInspectRequest) -> VideoInspectResponse:
    """
    Validate and extract FFprobe metadata for a video stored inside upload storage.
    """
    settings = get_settings()

    try:
        safe_path = resolve_safe_storage_path(
            payload.file_path,
            storage_kind="uploads",
            settings=settings,
        )
    except PathSafetyError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        metadata = await probe_and_validate_video(safe_path, settings=settings)
    except VideoValidationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc

    return VideoInspectResponse(
        valid=True,
        file_ref=f"uploads/{safe_path.name}",
        metadata=metadata,
    )
