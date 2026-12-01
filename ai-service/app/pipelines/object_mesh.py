"""
Object Mode Pipeline: FFmpeg frames -> COLMAP SfM -> Open3D mesh reconstruction -> GLB/OBJ export.
Kept strictly separate from Scene Mode Gaussian Splatting.

Executes Open3D Screened Poisson reconstruction inside an isolated Windows-spawn-compatible
multiprocessing child process so hard timeouts and cooperative cancellation can terminate
the native C++ operation cleanly. Exports vertex-colored .glb and geometry-only .obj
(no UV texture baking is claimed).
"""

import json
import multiprocessing
import os
from pathlib import Path
import queue as queue_mod
import shutil
import struct
import time
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger
import numpy as np
import open3d as o3d
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from app.config import Settings, get_settings
from app.pipelines.colmap_runner import MAX_POINTS3D, MAX_TRACK_LENGTH, run_colmap_sfm
from app.pipelines.video_frames import extract_frames
from app.schemas import JobStage
from app.services.job_manager import JobCancelledError, JobContext


class MeshReconstructionError(Exception):
    """Raised when point cloud validation, normal orientation, meshing, or export fails."""


def load_colmap_points3d(points3d_bin: Path) -> Tuple[np.ndarray, np.ndarray]:
    """
    Stream-parse COLMAP points3D.bin into (points_Nx3, colors_Nx3_float01).
    Validates binary structure, variable-length tracks, and finite coordinates.
    """
    if not points3d_bin.is_file():
        raise MeshReconstructionError("COLMAP points3D.bin file not found.")

    file_size = points3d_bin.stat().st_size
    if file_size < 8:
        raise MeshReconstructionError("Invalid or truncated points3D.bin header.")

    with points3d_bin.open("rb") as fh:
        pts_count = struct.unpack("<Q", fh.read(8))[0]
        if pts_count == 0:
            raise MeshReconstructionError("COLMAP points3D.bin contains zero 3D points.")
        if pts_count > MAX_POINTS3D:
            raise MeshReconstructionError(f"Unreasonable points3D count: {pts_count}")

        coords = np.empty((pts_count, 3), dtype=np.float64)
        colors = np.empty((pts_count, 3), dtype=np.float64)

        for idx in range(pts_count):
            rec = fh.read(43)
            if len(rec) < 43:
                raise MeshReconstructionError(f"Truncated point3D record at index {idx}.")
            _pid, x, y, z, r, g, b, _err = struct.unpack("<Q3d3Bd", rec)

            if not (np.isfinite(x) and np.isfinite(y) and np.isfinite(z)):
                raise MeshReconstructionError(f"Non-finite 3D coordinates at point index {idx}.")

            coords[idx] = (x, y, z)
            colors[idx] = (r / 255.0, g / 255.0, b / 255.0)

            track_hdr = fh.read(8)
            if len(track_hdr) < 8:
                raise MeshReconstructionError(f"Truncated track length at point index {idx}.")
            track_len = struct.unpack("<Q", track_hdr)[0]
            if track_len > MAX_TRACK_LENGTH:
                raise MeshReconstructionError(f"Unreasonable track length at point index {idx}.")

            track_bytes = track_len * 8
            if fh.tell() + track_bytes > file_size:
                raise MeshReconstructionError(f"Truncated track array at point index {idx}.")
            fh.seek(track_bytes, os.SEEK_CUR)

        if fh.tell() != file_size:
            raise MeshReconstructionError("Trailing or incomplete bytes in points3D.bin.")

    return coords, colors


def validate_point_cloud_quality(
    points: np.ndarray,
    min_points: int,
    min_linearity_ratio: float,
    degenerate_flatness_ratio: float,
    acceptable_flatness_ratio: float,
    min_voxel_occupancy: int,
) -> Tuple[str, List[str]]:
    """
    Classify point cloud geometry as 'acceptable', 'low_confidence', or reject 'degenerate'.
    """
    if len(points) < min_points:
        raise MeshReconstructionError(
            f"Insufficient point cloud density ({len(points)} points < minimum {min_points})."
        )

    if not np.all(np.isfinite(points)):
        raise MeshReconstructionError("Point cloud contains non-finite coordinates.")

    mins = points.min(axis=0)
    maxs = points.max(axis=0)
    extent = maxs - mins
    bbox_diag = float(np.linalg.norm(extent))
    if bbox_diag <= 1e-3:
        raise MeshReconstructionError("Point cloud bounding box is collapsed or zero-extent.")

    # Spatial occupancy on an 8x8x8 normalized grid
    safe_extent = np.where(extent > 1e-9, extent, 1.0)
    norm_pts = np.clip((points - mins) / safe_extent, 0.0, 0.999999)
    grid_coords = np.floor(norm_pts * 8.0).astype(np.int32)
    occupied_voxels = len(np.unique(grid_coords, axis=0))
    if occupied_voxels < min_voxel_occupancy:
        raise MeshReconstructionError(
            f"Point cloud is severely clustered ({occupied_voxels} occupied voxels < {min_voxel_occupancy})."
        )

    # PCA covariance eigenvalues (lambda1 >= lambda2 >= lambda3 >= 0)
    centered = points - points.mean(axis=0)
    cov = np.cov(centered, rowvar=False)
    eigenvalues = np.sort(np.linalg.eigvalsh(cov))[::-1]
    l1, l2, l3 = float(eigenvalues[0]), float(max(0.0, eigenvalues[1])), float(max(0.0, eigenvalues[2]))

    if l1 <= 1e-12 or (l2 / l1) < min_linearity_ratio:
        raise MeshReconstructionError(
            "Point cloud is degenerate or collinear (1D line); mesh reconstruction is unreliable."
        )

    flatness = l3 / l1
    if flatness < degenerate_flatness_ratio:
        raise MeshReconstructionError(
            "Point cloud is severely planar/degenerate (zero thickness); mesh reconstruction is unreliable."
        )

    warnings: List[str] = []
    if flatness < acceptable_flatness_ratio:
        warnings.append(
            f"Thin/near-planar geometry detected (flatness={flatness:.5f}); "
            "classified as low_confidence."
        )
        return "low_confidence", warnings

    return "acceptable", warnings


def deterministic_voxel_downsample(
    pcd: o3d.geometry.PointCloud,
    max_points: int,
) -> o3d.geometry.PointCloud:
    """Deterministically voxel-downsample a point cloud until len(points) <= max_points."""
    if len(pcd.points) <= max_points:
        return pcd

    pts = np.asarray(pcd.points)
    bbox_diag = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
    voxel_size = max(1e-5, bbox_diag / 256.0)

    down = pcd
    for _ in range(16):
        down = pcd.voxel_down_sample(voxel_size=voxel_size)
        if len(down.points) <= max_points:
            return down
        voxel_size *= 1.4

    return down


def validate_normals(
    normals: np.ndarray,
    points: np.ndarray,
    min_consistency: float,
) -> None:
    """Verify normals are finite, unit-length, and locally consistent across k-NN."""
    if len(normals) != len(points) or len(normals) == 0:
        raise MeshReconstructionError("Normal array size mismatch or empty.")

    if not np.all(np.isfinite(normals)):
        raise MeshReconstructionError("Estimated normals contain non-finite values.")

    norms = np.linalg.norm(normals, axis=1)
    if not np.all(np.abs(norms - 1.0) < 1e-2):
        raise MeshReconstructionError("Estimated normals are not unit-length.")

    k = min(7, len(points))
    if k >= 2:
        tree = cKDTree(points)
        _, idxs = tree.query(points, k=k)
        neighbor_idxs = idxs[:, 1:]
        dots = np.sum(normals[:, None, :] * normals[neighbor_idxs], axis=2)
        mean_dot = float(np.mean(dots))
        if mean_dot < min_consistency:
            raise MeshReconstructionError(
                f"Point cloud normal orientation is inconsistent (mean_dot={mean_dot:.3f} < {min_consistency})."
            )


def _filter_dominant_component(
    pcd: o3d.geometry.PointCloud,
    min_dominant_ratio: float,
    warnings: List[str],
) -> o3d.geometry.PointCloud:
    """
    Build k-NN connectivity graph and reject fragmented clouds where normal sign
    cannot be propagated reliably across disconnected islands.
    """
    pts = np.asarray(pcd.points)
    n = len(pts)
    k = min(15, n - 1)
    if k < 2:
        raise MeshReconstructionError("Too few points to build neighborhood graph.")

    tree = cKDTree(pts)
    _, idxs = tree.query(pts, k=k + 1)
    rows = np.repeat(np.arange(n), k)
    cols = idxs[:, 1:].ravel()
    data = np.ones(len(rows), dtype=np.int8)
    adj = csr_matrix((data, (rows, cols)), shape=(n, n))
    adj = adj + adj.T

    n_comp, labels = connected_components(adj, directed=False)
    if n_comp == 1:
        return pcd

    counts = np.bincount(labels)
    dominant_label = int(np.argmax(counts))
    dominant_ratio = float(counts[dominant_label]) / float(n)

    if dominant_ratio < min_dominant_ratio:
        raise MeshReconstructionError(
            f"Point cloud is fragmented into {n_comp} disconnected components "
            f"(dominant={dominant_ratio:.1%} < {min_dominant_ratio:.1%}); "
            "reliable normal orientation cannot be established."
        )

    keep_indices = np.where(labels == dominant_label)[0].tolist()
    discarded_frac = 1.0 - dominant_ratio
    warnings.append(
        f"Discarded {discarded_frac:.1%} points from minor disconnected components "
        "to preserve consistent normal orientation."
    )
    return pcd.select_by_index(keep_indices)


def _validate_glb_export(glb_path: Path, expected_vertices: int) -> None:
    """Verify GLB 2.0 container structure, JSON mesh attributes (POSITION + COLOR_0), and BIN chunk."""
    file_size = glb_path.stat().st_size
    if file_size < 28:
        raise MeshReconstructionError("Exported model.glb is truncated.")

    with glb_path.open("rb") as fh:
        header = fh.read(12)
        magic, version, total_length = struct.unpack("<4sII", header)
        if magic != b"glTF" or version != 2 or total_length != file_size:
            raise MeshReconstructionError("Exported model.glb has an invalid GLB 2.0 header.")

        json_header = fh.read(8)
        json_len, json_type = struct.unpack("<II", json_header)
        if json_type != 0x4E4F534A or 20 + json_len > file_size:
            raise MeshReconstructionError("Exported model.glb is missing a valid JSON chunk.")
        json_bytes = fh.read(json_len)
        try:
            gltf = json.loads(json_bytes.decode("utf-8"))
        except Exception as exc:
            raise MeshReconstructionError("Exported model.glb contains malformed glTF JSON.") from exc

        remaining = file_size - (20 + json_len)
        if remaining > 0:
            bin_header = fh.read(8)
            if len(bin_header) < 8:
                raise MeshReconstructionError("Exported model.glb has a truncated binary buffer chunk.")
            bin_len, bin_type = struct.unpack("<II", bin_header)
            if bin_type != 0x004E4942 or 20 + json_len + 8 + bin_len > file_size:
                raise MeshReconstructionError("Exported model.glb has an invalid binary buffer chunk.")
        else:
            buffers = gltf.get("buffers") or []
            if not buffers or not str(buffers[0].get("uri", "")).startswith("data:") or buffers[0].get("byteLength", 0) <= 0:
                raise MeshReconstructionError("Exported model.glb is missing mesh buffer data.")

    meshes = gltf.get("meshes") or []
    if not meshes or not (meshes[0].get("primitives") or []):
        raise MeshReconstructionError("Exported model.glb contains no mesh primitives.")

    attrs = meshes[0]["primitives"][0].get("attributes") or {}
    if "POSITION" not in attrs:
        raise MeshReconstructionError("Exported model.glb is missing POSITION attribute.")
    if "COLOR_0" not in attrs:
        raise MeshReconstructionError("Exported model.glb did not preserve vertex colors (COLOR_0).")

    accessors = gltf.get("accessors") or []
    buffer_views = gltf.get("bufferViews") or []
    buffers = gltf.get("buffers") or []
    if not buffer_views or not buffers or buffers[0].get("byteLength", 0) <= 0:
        raise MeshReconstructionError("Exported model.glb is missing valid bufferViews or buffers.")

    pos_idx = attrs["POSITION"]
    col_idx = attrs["COLOR_0"]
    if (
        pos_idx >= len(accessors)
        or accessors[pos_idx].get("count", 0) != expected_vertices
        or accessors[pos_idx].get("type") != "VEC3"
    ):
        raise MeshReconstructionError("Exported model.glb POSITION accessor is invalid.")
    if (
        col_idx >= len(accessors)
        or accessors[col_idx].get("count", 0) != expected_vertices
        or accessors[col_idx].get("type") not in ("VEC3", "VEC4")
    ):
        raise MeshReconstructionError("Exported model.glb COLOR_0 accessor is invalid.")

    for acc_idx in (pos_idx, col_idx):
        bv_idx = accessors[acc_idx].get("bufferView")
        if bv_idx is None or bv_idx >= len(buffer_views) or buffer_views[bv_idx].get("byteLength", 0) <= 0:
            raise MeshReconstructionError("Exported model.glb has an invalid bufferView reference.")


def _reconstruct_and_export_core(params: Dict[str, Any]) -> Dict[str, Any]:
    """Core Open3D reconstruction & export executed inside child process."""
    points3d_bin = Path(params["points3d_bin"])
    out_dir = Path(params["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    coords, colors = load_colmap_points3d(points3d_bin)
    raw_count = len(coords)

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(coords)
    pcd.colors = o3d.utility.Vector3dVector(colors)

    if len(pcd.points) > params["max_mesh_points"]:
        pcd = deterministic_voxel_downsample(pcd, params["max_mesh_points"])

    # Statistical outlier removal
    pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.0)
    filtered_pts = np.asarray(pcd.points)

    quality, warnings = validate_point_cloud_quality(
        filtered_pts,
        min_points=params["min_mesh_points"],
        min_linearity_ratio=params["min_linearity_ratio"],
        degenerate_flatness_ratio=params["degenerate_flatness_ratio"],
        acceptable_flatness_ratio=params["acceptable_flatness_ratio"],
        min_voxel_occupancy=params["min_voxel_occupancy"],
    )

    pcd = _filter_dominant_component(
        pcd,
        min_dominant_ratio=params["min_dominant_component_ratio"],
        warnings=warnings,
    )
    filtered_pts = np.asarray(pcd.points)

    # Re-validate after dominant-component filtering
    quality_after, extra_warnings = validate_point_cloud_quality(
        filtered_pts,
        min_points=params["min_mesh_points"],
        min_linearity_ratio=params["min_linearity_ratio"],
        degenerate_flatness_ratio=params["degenerate_flatness_ratio"],
        acceptable_flatness_ratio=params["acceptable_flatness_ratio"],
        min_voxel_occupancy=params["min_voxel_occupancy"],
    )
    if quality_after == "low_confidence":
        quality = "low_confidence"
    for w in extra_warnings:
        if w not in warnings:
            warnings.append(w)

    bbox_diag = float(np.linalg.norm(filtered_pts.max(axis=0) - filtered_pts.min(axis=0)))
    radius = max(1e-4, 0.1 * bbox_diag)
    pcd.estimate_normals(
        search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=radius, max_nn=30)
    )

    k_orient = min(15, max(2, len(filtered_pts) - 1))
    try:
        pcd.orient_normals_consistent_tangent_plane(k_orient)
    except Exception as exc:
        raise MeshReconstructionError(
            f"Consistent tangent-plane normal orientation failed: {exc}"
        ) from exc

    validate_normals(
        np.asarray(pcd.normals),
        filtered_pts,
        min_consistency=params["min_normal_consistency"],
    )

    # Screened Poisson Surface Reconstruction
    mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
        pcd,
        depth=params["poisson_depth"],
    )
    densities_arr = np.asarray(densities)
    if len(densities_arr) > 0:
        threshold = float(np.quantile(densities_arr, 0.05))
        mesh.remove_vertices_by_mask(densities_arr < threshold)

    # Crop to padded point-cloud bounding box
    mins = filtered_pts.min(axis=0)
    maxs = filtered_pts.max(axis=0)
    pad = np.maximum((maxs - mins) * 0.05, 1e-4)
    bbox = o3d.geometry.AxisAlignedBoundingBox(mins - pad, maxs + pad)
    mesh = mesh.crop(bbox)

    # Clean mesh geometry
    mesh.remove_degenerate_triangles()
    mesh.remove_duplicated_triangles()
    mesh.remove_duplicated_vertices()
    mesh.remove_non_manifold_edges()
    mesh.compute_vertex_normals()

    verts = np.asarray(mesh.vertices)
    tris = np.asarray(mesh.triangles)
    if len(verts) < 100 or len(tris) < 100:
        raise MeshReconstructionError(
            f"Reconstructed mesh is too small or empty (vertices={len(verts)}, triangles={len(tris)})."
        )
    if not np.all(np.isfinite(verts)):
        raise MeshReconstructionError("Reconstructed mesh contains non-finite vertices.")
    if not mesh.has_vertex_normals() or not np.all(np.isfinite(np.asarray(mesh.vertex_normals))):
        raise MeshReconstructionError("Reconstructed mesh contains invalid vertex normals.")

    area = float(mesh.get_surface_area())
    if not np.isfinite(area) or area <= 0.0:
        raise MeshReconstructionError("Reconstructed mesh has zero or invalid surface area.")

    if not mesh.has_vertex_colors():
        raise MeshReconstructionError("Reconstructed mesh lost vertex color attributes.")

    glb_path = out_dir / "model.glb"
    obj_path = out_dir / "model.obj"

    if not o3d.io.write_triangle_mesh(str(glb_path), mesh) or not glb_path.is_file() or glb_path.stat().st_size == 0:
        raise MeshReconstructionError("Failed to export valid model.glb.")
    if not o3d.io.write_triangle_mesh(str(obj_path), mesh) or not obj_path.is_file() or obj_path.stat().st_size == 0:
        raise MeshReconstructionError("Failed to export valid model.obj.")

    # Validate exported OBJ geometry via Open3D reload
    reloaded_obj = o3d.io.read_triangle_mesh(str(obj_path))
    if not reloaded_obj.has_vertices() or not reloaded_obj.has_triangles():
        raise MeshReconstructionError("Exported model.obj failed reload geometry check.")

    # Validate exported GLB 2.0 binary container, JSON attributes (POSITION + COLOR_0), and BIN chunk
    _validate_glb_export(glb_path, expected_vertices=len(verts))

    return {
        "point_count": raw_count,
        "filtered_count": len(filtered_pts),
        "vertex_count": len(verts),
        "triangle_count": len(tris),
        "surface_area": round(area, 6),
        "quality_classification": quality,
        "warnings": warnings,
        "glb_size_bytes": glb_path.stat().st_size,
        "obj_size_bytes": obj_path.stat().st_size,
    }


def _mesh_worker_process(params: Dict[str, Any], result_queue: Any) -> None:
    """Module-level picklable child process entrypoint for Windows 'spawn'."""
    try:
        result = _reconstruct_and_export_core(params)
        result_queue.put({"ok": True, "result": result})
    except MeshReconstructionError as exc:
        result_queue.put({"ok": False, "error": str(exc)})
    except MemoryError:
        result_queue.put({"ok": False, "error": "Out of memory during Open3D mesh reconstruction."})
    except Exception as exc:
        result_queue.put({"ok": False, "error": f"Mesh reconstruction failed: {type(exc).__name__}"})


def _dir_size_bytes(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


def _cleanup_output_dir(out_dir: Path, outputs_root: Path) -> None:
    resolved_root = outputs_root.resolve(strict=False)
    resolved_out = out_dir.resolve(strict=False)
    if resolved_out.is_relative_to(resolved_root) and resolved_out != resolved_root:
        shutil.rmtree(resolved_out, ignore_errors=True)


def reconstruct_object_mesh(
    points3d_bin: Path,
    workspace_dir: Path,
    ctx: Optional[JobContext] = None,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """
    Run Open3D mesh reconstruction in an isolated spawn child process with hard timeout,
    cooperative cancellation, combined disk budget enforcement, and safe cleanup.
    """
    if settings is None:
        settings = get_settings()

    resolved_jobs = settings.jobs_dir.resolve(strict=False)
    resolved_outputs = settings.output_dir.resolve(strict=False)

    if workspace_dir.is_symlink() or points3d_bin.is_symlink():
        raise MeshReconstructionError("Symlink paths are not allowed.")

    resolved_ws = workspace_dir.resolve(strict=False)
    if not resolved_ws.is_relative_to(resolved_jobs) or resolved_ws == resolved_jobs:
        raise MeshReconstructionError("Job workspace is outside allowed jobs storage.")

    resolved_pts = points3d_bin.resolve(strict=False)
    if not resolved_pts.is_relative_to(resolved_ws):
        raise MeshReconstructionError("points3D.bin must reside inside the current job workspace.")
    if not resolved_pts.is_file():
        raise MeshReconstructionError("COLMAP points3D.bin file does not exist.")

    job_folder_name = resolved_ws.name
    out_dir = resolved_outputs / job_folder_name
    if out_dir.is_symlink():
        raise MeshReconstructionError("Symlink output directory is not allowed.")
    out_dir.mkdir(parents=True, exist_ok=True)

    max_disk_bytes = settings.max_job_disk_mb * 1024 * 1024
    if _dir_size_bytes(resolved_ws) + _dir_size_bytes(out_dir) > max_disk_bytes:
        _cleanup_output_dir(out_dir, resolved_outputs)
        raise MeshReconstructionError(
            f"Combined job disk usage exceeded {settings.max_job_disk_mb} MB before meshing."
        )

    params = {
        "points3d_bin": str(resolved_pts),
        "out_dir": str(out_dir),
        "min_mesh_points": settings.min_mesh_points,
        "max_mesh_points": settings.max_mesh_points,
        "poisson_depth": settings.mesh_poisson_depth,
        "min_linearity_ratio": settings.mesh_min_linearity_ratio,
        "degenerate_flatness_ratio": settings.mesh_degenerate_flatness_ratio,
        "acceptable_flatness_ratio": settings.mesh_acceptable_flatness_ratio,
        "min_voxel_occupancy": settings.mesh_min_voxel_occupancy,
        "min_dominant_component_ratio": settings.mesh_min_dominant_component_ratio,
        "min_normal_consistency": settings.mesh_min_normal_consistency,
    }

    mp_ctx = multiprocessing.get_context("spawn")
    result_queue = mp_ctx.Queue(maxsize=1)
    proc = mp_ctx.Process(target=_mesh_worker_process, args=(params, result_queue))

    if ctx is not None:
        ctx.raise_if_cancelled()
        ctx.update_stage(JobStage.GENERATING_OUTPUT, 88)

    proc.start()
    deadline = time.monotonic() + settings.mesh_timeout_seconds
    next_disk_check = time.monotonic() + 0.6

    try:
        while proc.is_alive():
            if ctx is not None and ctx.is_cancelled():
                proc.terminate()
                proc.join(timeout=3.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join()
                _cleanup_output_dir(out_dir, resolved_outputs)
                raise JobCancelledError("Mesh reconstruction cancelled by request.")

            now = time.monotonic()
            if now > deadline:
                proc.terminate()
                proc.join(timeout=3.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join()
                _cleanup_output_dir(out_dir, resolved_outputs)
                raise MeshReconstructionError(
                    f"Mesh reconstruction timed out after {settings.mesh_timeout_seconds}s."
                )

            if now >= next_disk_check:
                if _dir_size_bytes(resolved_ws) + _dir_size_bytes(out_dir) > max_disk_bytes:
                    proc.terminate()
                    proc.join(timeout=3.0)
                    if proc.is_alive():
                        proc.kill()
                        proc.join()
                    _cleanup_output_dir(out_dir, resolved_outputs)
                    raise MeshReconstructionError(
                        f"Combined job disk usage exceeded {settings.max_job_disk_mb} MB during meshing."
                    )
                next_disk_check = now + 0.6

            time.sleep(0.15)

        proc.join()

        if ctx is not None and ctx.is_cancelled():
            _cleanup_output_dir(out_dir, resolved_outputs)
            raise JobCancelledError("Mesh reconstruction cancelled by request.")

        try:
            msg = result_queue.get_nowait()
        except queue_mod.Empty:
            _cleanup_output_dir(out_dir, resolved_outputs)
            raise MeshReconstructionError(
                f"Mesh worker exited unexpectedly (exit code {proc.exitcode})."
            )

        if not msg.get("ok"):
            _cleanup_output_dir(out_dir, resolved_outputs)
            raise MeshReconstructionError(msg.get("error") or "Mesh reconstruction failed.")

        if _dir_size_bytes(resolved_ws) + _dir_size_bytes(out_dir) > max_disk_bytes:
            _cleanup_output_dir(out_dir, resolved_outputs)
            raise MeshReconstructionError(
                f"Combined job disk usage exceeded {settings.max_job_disk_mb} MB after export."
            )

        res = msg["result"]
        if ctx is not None:
            ctx.update_stage(JobStage.GENERATING_OUTPUT, 98)

        return {
            **res,
            "uv_textured": False,
            "vertex_colored": True,
            "output_files": [
                {
                    "format": "glb",
                    "relative_path": f"outputs/{job_folder_name}/model.glb",
                    "size_bytes": res["glb_size_bytes"],
                    "vertex_colored": True,
                    "uv_textured": False,
                },
                {
                    "format": "obj",
                    "relative_path": f"outputs/{job_folder_name}/model.obj",
                    "size_bytes": res["obj_size_bytes"],
                    "vertex_colored": False,
                    "uv_textured": False,
                    "note": "Geometry-only OBJ export; Open3D does not generate UV textures.",
                },
            ],
        }
    finally:
        result_queue.close()
        result_queue.join_thread()


def run_object_pipeline(
    ctx: JobContext,
    video_path: Path,
    workspace_dir: Path,
    settings: Optional[Settings] = None,
) -> dict:
    """
    Object Mode worker:
    1. FFmpeg frame extraction
    2. COLMAP CPU-only sparse SfM
    3. Open3D Poisson mesh reconstruction + GLB/OBJ export & validation
    """
    if settings is None:
        settings = get_settings()

    if not video_path.is_file():
        raise FileNotFoundError("Input video is missing from upload storage.")
    if not workspace_dir.is_dir():
        raise FileNotFoundError("Job workspace directory is missing.")

    logger.info("[Object Pipeline] Starting job_id={}", ctx.job_id)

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

    mesh_result = reconstruct_object_mesh(
        points3d_bin=sfm.model_dir / "points3D.bin",
        workspace_dir=workspace_dir,
        ctx=ctx,
        settings=settings,
    )

    logger.info(
        "[Object Pipeline] Mesh complete for job_id={}: verts={} tris={} quality={}",
        ctx.job_id,
        mesh_result["vertex_count"],
        mesh_result["triangle_count"],
        mesh_result["quality_classification"],
    )

    return {
        "mode": "object",
        "frame_count": extraction.frame_count,
        "image_format": extraction.image_format,
        "sfm_completed": True,
        "mesh_completed": True,
        "registered_images": sfm.registered_images,
        "points3d_count": sfm.points3d_count,
        "camera_model": sfm.camera_model,
        "sparse_ref": sfm.reconstruction_ref,
        **mesh_result,
    }
