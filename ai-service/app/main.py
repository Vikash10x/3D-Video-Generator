"""
FastAPI entrypoint for Video2Reality AI processing service.

Object-to-Mesh and Scene-to-Gaussian-Splat pipelines are intentionally
separated and will be implemented in Phases 7-9.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers.health import router as health_router
from app.routers.videos import router as videos_router

settings = get_settings()

app = FastAPI(
    title="Video2Reality AI — Processing Service",
    description=(
        "Python 3.11 FastAPI service for video frame extraction, COLMAP camera pose "
        "estimation, Object-to-Mesh (Open3D), and Scene-to-Gaussian-Splatting."
    ),
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(videos_router)


@app.get("/", tags=["Root"])
async def root() -> dict:
    return {
        "service": settings.service_name,
        "status": "running",
        "compute_mode": "gpu" if settings.use_gpu else "cpu",
        "docs": "/docs",
        "health": "/health",
    }
