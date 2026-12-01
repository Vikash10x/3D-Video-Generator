"""Comprehensive tests for Open3D Object-to-Mesh reconstruction (Phase 8 Step 2)."""

import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import open3d as o3d

from app.config import Settings
from app.pipelines.colmap_runner import ColmapResult
from app.pipelines.object_mesh import (
    MeshReconstructionError,
    deterministic_voxel_downsample,
    load_colmap_points3d,
    reconstruct_object_mesh,
    run_object_pipeline,
    validate_normals,
    validate_point_cloud_quality,
)
from app.schemas import JobStatus, ProcessingMode
from app.services.job_manager import JobManager


def _write_points3d_bin(path: Path, points: np.ndarray, colors_rgb_u8: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        fh.write(struct.pack("<Q", len(points)))
        for idx, (pt, col) in enumerate(zip(points, colors_rgb_u8)):
            fh.write(
                struct.pack(
                    "<Q3d3Bd",
                    idx + 1,
                    float(pt[0]),
                    float(pt[1]),
                    float(pt[2]),
                    int(col[0]),
                    int(col[1]),
                    int(col[2]),
                    0.5,
                )
            )
            fh.write(struct.pack("<Q", 0))  # track_len = 0


def _sample_sphere_points(n: int = 800, seed: int = 7) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    pts = rng.normal(size=(n, 3))
    pts /= np.linalg.norm(pts, axis=1, keepdims=True)
    pts *= 0.5
    cols = np.clip(((pts + 0.5) * 255.0), 0, 255).astype(np.uint8)
    return pts, cols


def _sample_cube_points(n_per_face: int = 120, seed: int = 11) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    faces = []
    for axis in range(3):
        for sign in (-0.5, 0.5):
            p = rng.uniform(-0.5, 0.5, size=(n_per_face, 3))
            p[:, axis] = sign
            faces.append(p)
    pts = np.vstack(faces)
    cols = np.full((len(pts), 3), [80, 160, 240], dtype=np.uint8)
    return pts, cols


def _slow_spawn_worker(_params, _queue) -> None:
    """Top-level picklable slow worker used for timeout/cancellation tests."""
    time.sleep(10.0)


class TestObjectMeshReconstruction(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_mesh_test_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        cls.sample_mp4 = cls.upload_dir / "object_sample.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", "testsrc=size=320x240:rate=10",
                "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(cls.sample_mp4),
            ],
            check=True,
            capture_output=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        defaults = dict(
            api_secret="test_mesh_secret_1234",
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
            min_mesh_points=300,
            max_mesh_points=150000,
            mesh_poisson_depth=6,
            mesh_timeout_seconds=180,
            max_job_disk_mb=500,
            job_max_workers=1,
            callback_enabled=False,
        )
        defaults.update(overrides)
        return Settings(**defaults)

    def _make_job_ws(self, name: str) -> Path:
        ws = self.jobs_dir / name
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def test_01_synthetic_sphere_reconstruction_and_glb_obj_export(self) -> None:
        """Validates Open3D Poisson reconstruction algorithm on a known sphere cloud."""
        settings = self._make_settings()
        ws = self._make_job_ws("job_sphere")
        pts, cols = _sample_sphere_points(n=900)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        res = reconstruct_object_mesh(pts_bin, ws, settings=settings)
        self.assertEqual(res["quality_classification"], "acceptable")
        self.assertGreaterEqual(res["vertex_count"], 100)
        self.assertGreaterEqual(res["triangle_count"], 100)
        self.assertGreater(res["surface_area"], 0.0)
        self.assertTrue(res["vertex_colored"])
        self.assertFalse(res["uv_textured"])

        glb_file = self.outputs_dir / "job_sphere" / "model.glb"
        obj_file = self.outputs_dir / "job_sphere" / "model.obj"
        self.assertTrue(glb_file.is_file())
        self.assertTrue(obj_file.is_file())

        reloaded_obj = o3d.io.read_triangle_mesh(str(obj_file))
        self.assertTrue(reloaded_obj.has_vertices())
        self.assertTrue(reloaded_obj.has_triangles())
        from app.pipelines.object_mesh import _validate_glb_export
        _validate_glb_export(glb_file, expected_vertices=res["vertex_count"])

    def test_02_synthetic_cube_reconstruction(self) -> None:
        settings = self._make_settings()
        ws = self._make_job_ws("job_cube")
        pts, cols = _sample_cube_points(n_per_face=140)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        res = reconstruct_object_mesh(pts_bin, ws, settings=settings)
        self.assertEqual(res["quality_classification"], "acceptable")
        self.assertGreaterEqual(res["vertex_count"], 100)
        self.assertGreaterEqual(res["triangle_count"], 100)

    def test_03_valid_thin_object_low_confidence_classification(self) -> None:
        """A thin book/phone (~1.0 x 0.6 x 0.03) should classify as low_confidence and succeed."""
        settings = self._make_settings()
        ws = self._make_job_ws("job_thin_book")
        rng = np.random.default_rng(19)
        top = np.column_stack([rng.uniform(-0.5, 0.5, 400), rng.uniform(-0.3, 0.3, 400), np.full(400, 0.015)])
        bot = np.column_stack([rng.uniform(-0.5, 0.5, 400), rng.uniform(-0.3, 0.3, 400), np.full(400, -0.015)])
        pts = np.vstack([top, bot])
        cols = np.full((len(pts), 3), [180, 120, 90], dtype=np.uint8)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        res = reconstruct_object_mesh(pts_bin, ws, settings=settings)
        self.assertEqual(res["quality_classification"], "low_confidence")
        self.assertTrue(any("low_confidence" in w for w in res["warnings"]))
        self.assertGreaterEqual(res["triangle_count"], 100)

    def test_04_reject_sparse_collinear_flat_and_clustered_clouds(self) -> None:
        rng = np.random.default_rng(23)

        # Too sparse (< 300)
        with self.assertRaises(MeshReconstructionError):
            validate_point_cloud_quality(rng.uniform(-1, 1, (100, 3)), 300, 0.002, 0.0005, 0.01, 10)

        # Collinear 1D line
        line_pts = np.column_stack([np.linspace(-1, 1, 400), np.zeros(400), np.zeros(400)])
        with self.assertRaises(MeshReconstructionError):
            validate_point_cloud_quality(line_pts, 300, 0.002, 0.0005, 0.01, 10)

        # Truly flat 2D sheet (zero thickness)
        flat_pts = np.column_stack([rng.uniform(-1, 1, 400), rng.uniform(-1, 1, 400), np.zeros(400)])
        with self.assertRaises(MeshReconstructionError):
            validate_point_cloud_quality(flat_pts, 300, 0.002, 0.0005, 0.01, 10)

        # Severely clustered (points in 2 tiny corners far apart -> < 10 occupied voxels)
        c1 = rng.normal(0.0, 0.001, size=(200, 3))
        c2 = rng.normal(10.0, 0.001, size=(200, 3))
        with self.assertRaises(MeshReconstructionError):
            validate_point_cloud_quality(np.vstack([c1, c2]), 300, 0.002, 0.0005, 0.01, 10)

    def test_05_reject_disconnected_components_and_inconsistent_normals(self) -> None:
        settings = self._make_settings()
        ws = self._make_job_ws("job_disconnected")
        rng = np.random.default_rng(31)

        # Two equal disconnected islands (50% / 50% < 80% threshold), each spread across voxels
        island1, _ = _sample_sphere_points(250, seed=31)
        island2, _ = _sample_sphere_points(250, seed=32)
        island2 = island2 + np.array([1.8, 0.0, 0.0])
        pts = np.vstack([island1, island2])
        cols = np.full((len(pts), 3), 200, dtype=np.uint8)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        with self.assertRaises(MeshReconstructionError) as ctx:
            reconstruct_object_mesh(pts_bin, ws, settings=settings)
        self.assertIn("disconnected", str(ctx.exception).lower())

        # Inconsistent random normals check
        grid_pts = rng.uniform(-1, 1, size=(100, 3))
        rand_norms = rng.normal(size=(100, 3))
        rand_norms /= np.linalg.norm(rand_norms, axis=1, keepdims=True)
        with self.assertRaises(MeshReconstructionError):
            validate_normals(rand_norms, grid_pts, min_consistency=0.30)

    def test_06_malformed_colmap_points3d_rejected(self) -> None:
        bad_bin = self.jobs_dir / "bad_points3D.bin"
        bad_bin.write_bytes(struct.pack("<Q", 5) + b"\x00\x01\x02")
        with self.assertRaises(MeshReconstructionError):
            load_colmap_points3d(bad_bin)

    def test_07_deterministic_voxel_downsampling(self) -> None:
        pts, cols = _sample_sphere_points(n=2000)
        pcd = o3d.geometry.PointCloud()
        pcd.points = o3d.utility.Vector3dVector(pts)
        pcd.colors = o3d.utility.Vector3dVector(cols / 255.0)

        down = deterministic_voxel_downsample(pcd, max_points=600)
        self.assertLessEqual(len(down.points), 600)
        self.assertGreater(len(down.points), 100)

    def test_08_hard_timeout_terminates_child_and_cleans_outputs(self) -> None:
        settings = self._make_settings(mesh_timeout_seconds=1)
        ws = self._make_job_ws("job_mesh_timeout")
        pts, cols = _sample_sphere_points(n=400)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        with patch("app.pipelines.object_mesh._mesh_worker_process", _slow_spawn_worker):
            with self.assertRaises(MeshReconstructionError) as ctx:
                reconstruct_object_mesh(pts_bin, ws, settings=settings)
            self.assertIn("timed out", str(ctx.exception))

        self.assertFalse((self.outputs_dir / "job_mesh_timeout").exists())

    def test_09_cooperative_cancellation_terminates_child_and_cleans_outputs(self) -> None:
        settings = self._make_settings(mesh_timeout_seconds=30)
        ws = self._make_job_ws("job_mesh_cancel")
        pts, cols = _sample_sphere_points(n=400)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)
        manager = JobManager(settings=settings)

        try:
            with patch("app.pipelines.object_mesh._mesh_worker_process", _slow_spawn_worker):
                rec = manager.submit_job(
                    ProcessingMode.OBJECT,
                    "uploads/object_sample.mp4",
                    lambda ctx: reconstruct_object_mesh(pts_bin, ws, ctx=ctx, settings=settings),
                )
                time.sleep(0.4)
                manager.cancel_job(rec.job_id)

                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    cur = manager.get_job(rec.job_id)
                    if cur and cur.status == JobStatus.CANCELLED:
                        break
                    time.sleep(0.05)

            self.assertEqual(manager.get_job(rec.job_id).status, JobStatus.CANCELLED)
            self.assertFalse((self.outputs_dir / "job_mesh_cancel").exists())
            self.assertTrue(self.sample_mp4.is_file())
        finally:
            manager.shutdown(wait=True)

    def test_10_disk_budget_enforced(self) -> None:
        settings = self._make_settings(max_job_disk_mb=1)
        ws = self._make_job_ws("job_mesh_disk")
        pts, cols = _sample_sphere_points(n=400)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)
        # Create >1MB file inside job workspace
        (ws / "large_dummy.bin").write_bytes(b"x" * (1024 * 1024 + 50))

        with self.assertRaises(MeshReconstructionError) as ctx:
            reconstruct_object_mesh(pts_bin, ws, settings=settings)
        self.assertIn("disk usage", str(ctx.exception).lower())
        self.assertFalse((self.outputs_dir / "job_mesh_disk").exists())

    def test_11_run_object_pipeline_integration(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frames=4)
        ws = self._make_job_ws("job_full_obj_pipe")
        pts, cols = _sample_sphere_points(n=700)
        pts_bin = ws / "colmap" / "sparse" / "0" / "points3D.bin"
        _write_points3d_bin(pts_bin, pts, cols)

        fake_sfm = ColmapResult(
            colmap_dir=ws / "colmap",
            sparse_dir=ws / "colmap" / "sparse",
            model_dir=ws / "colmap" / "sparse" / "0",
            input_frame_count=4,
            registered_images=4,
            points3d_count=700,
            camera_count=1,
            camera_model="SIMPLE_RADIAL",
            reconstruction_ref="jobs/job_full_obj_pipe/colmap/sparse/0",
        )

        manager = JobManager(settings=settings)
        try:
            with patch("app.pipelines.object_mesh.run_colmap_sfm", return_value=fake_sfm):
                rec = manager.submit_job(
                    ProcessingMode.OBJECT,
                    "uploads/object_sample.mp4",
                    lambda ctx: run_object_pipeline(ctx, self.sample_mp4, ws, settings=settings),
                )
                deadline = time.monotonic() + 20.0
                while time.monotonic() < deadline:
                    cur = manager.get_job(rec.job_id)
                    if cur and cur.status in {JobStatus.COMPLETED, JobStatus.FAILED}:
                        break
                    time.sleep(0.05)

            final = manager.get_job(rec.job_id)
            self.assertEqual(final.status, JobStatus.COMPLETED, final.error_message)
            self.assertTrue((self.outputs_dir / "job_full_obj_pipe" / "model.glb").is_file())
            self.assertTrue((self.outputs_dir / "job_full_obj_pipe" / "model.obj").is_file())
        finally:
            manager.shutdown(wait=True)


if __name__ == "__main__":
    unittest.main()
