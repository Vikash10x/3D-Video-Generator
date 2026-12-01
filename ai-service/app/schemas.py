"""Pydantic schemas for AI processing jobs and health responses."""

from enum import Enum
from typing import Dict, Optional
from pydantic import BaseModel


class ProcessingMode(str, Enum):
    OBJECT = "object"
    SCENE = "scene"


class DependencyStatus(BaseModel):
    status: str
    version: Optional[str] = None
    detail: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    service: str
    python_version: str
    compute_mode: str
    gpu_enabled: bool
    dependencies: Dict[str, DependencyStatus]
    pipelines: Dict[str, str]
