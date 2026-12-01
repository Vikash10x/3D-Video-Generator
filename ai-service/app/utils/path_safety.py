"""Safe storage path resolution and traversal/symlink protection."""

from pathlib import Path, PurePosixPath
from typing import Literal, Optional

from app.config import Settings, get_settings

StorageKind = Literal["uploads", "jobs", "outputs"]


class PathSafetyError(ValueError):
    """Raised when a file path fails safety or containment checks."""


def _get_storage_root(storage_kind: StorageKind, settings: Settings) -> Path:
    mapping = {
        "uploads": settings.upload_dir,
        "jobs": settings.jobs_dir,
        "outputs": settings.output_dir,
    }
    if storage_kind not in mapping:
        raise PathSafetyError(f"Unsupported storage root: {storage_kind}")
    return mapping[storage_kind].resolve(strict=False)


def resolve_safe_storage_path(
    relative_ref: str,
    storage_kind: StorageKind = "uploads",
    settings: Optional[Settings] = None,
) -> Path:
    """
    Resolve a client-supplied relative reference strictly inside the configured storage root.
    Rejects absolute paths, drive letters, backslashes, '..', NUL bytes, and symlinks.
    """
    if settings is None:
        settings = get_settings()

    if not isinstance(relative_ref, str):
        raise PathSafetyError("File path must be a string.")

    raw = relative_ref.strip()
    if not raw or "\x00" in raw:
        raise PathSafetyError("File path cannot be empty or contain NUL bytes.")

    # Reject backslashes / Windows drive prefixes / UNC paths
    if "\\" in raw or ":" in raw or raw.startswith("/"):
        raise PathSafetyError("Absolute paths, drive prefixes, and backslashes are not allowed.")

    posix = PurePosixPath(raw)
    if posix.is_absolute() or any(part in ("", ".", "..") for part in posix.parts):
        raise PathSafetyError("Invalid relative path or path traversal detected.")

    # Normalize optional storage_kind prefix (e.g. "uploads/file.mp4" -> "file.mp4")
    parts = list(posix.parts)
    if len(parts) >= 2 and parts[0] == storage_kind:
        parts = parts[1:]

    if not parts:
        raise PathSafetyError("File path must point to a file inside storage.")

    root = _get_storage_root(storage_kind, settings)

    # Walk each path segment to reject any existing symlink before resolving
    current = root
    for segment in parts:
        current = current / segment
        if current.is_symlink():
            raise PathSafetyError("Symlinks are not permitted inside storage.")

    resolved = current.resolve(strict=False)
    if resolved == root or not resolved.is_relative_to(root):
        raise PathSafetyError("Resolved path escapes the allowed storage directory.")

    return resolved
