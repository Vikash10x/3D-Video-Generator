"""Health check endpoint for the Python AI processing service."""

import importlib
import platform
import shutil
import subprocess
from fastapi import APIRouter

from app.config import get_settings
from app.schemas import DependencyStatus, HealthResponse

router = APIRouter(tags=["Health"])


def _check_binary(binary_name: str, version_flag: str = "-version") -> DependencyStatus:
    """Check if a CLI binary is available on PATH without crashing."""
    resolved = shutil.which(binary_name)
    if not resolved:
        return DependencyStatus(status="not installed", detail=f"{binary_name} not found on PATH")
    try:
        proc = subprocess.run(
            [resolved, version_flag],
            capture_output=True,
            text=True,
            timeout=5,
        )
        first_line = (proc.stdout or proc.stderr or "").splitlines()[0].strip() if (proc.stdout or proc.stderr) else ""
        return DependencyStatus(status="available", version=first_line[:80] or None)
    except Exception as exc:
        return DependencyStatus(status="error", detail=str(exc))


def _check_python_package(module_name: str) -> DependencyStatus:
    """Safely check whether an optional Python package is installed."""
    try:
        mod = importlib.import_module(module_name)
        version = getattr(mod, "__version__", None)
        return DependencyStatus(status="installed", version=str(version) if version else None)
    except ImportError:
        return DependencyStatus(status="not installed")
    except Exception as exc:
        return DependencyStatus(status="error", detail=str(exc))


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Report service health and individual dependency availability."""
    settings = get_settings()

    dependencies = {
        "ffmpeg": _check_binary(settings.ffmpeg_path, "-version"),
        "ffprobe": _check_binary(settings.ffprobe_path, "-version"),
        "colmap": _check_binary(settings.colmap_path, "--version"),
        "open3d": _check_python_package("open3d"),
        "torch": _check_python_package("torch"),
        "nerfstudio": _check_python_package("nerfstudio"),
    }

    return HealthResponse(
        status="ok",
        service=settings.service_name,
        python_version=platform.python_version(),
        compute_mode="gpu" if settings.use_gpu else "cpu",
        gpu_enabled=settings.use_gpu,
        dependencies=dependencies,
        pipelines={
            "object_mesh": "not_implemented (planned Phase 8)",
            "scene_splat": "not_implemented (planned Phase 9)",
        },
    )
