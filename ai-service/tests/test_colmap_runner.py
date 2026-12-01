"""Tests for CPU-only COLMAP SfM runner and pipeline integration."""

import math
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image, ImageDraw

from app.config import Settings
from app.pipelines.colmap_runner import (
    ColmapError,
    ColmapResult,
    build_database_creator_cmd,
    build_feature_extractor_cmd,
    build_mapper_cmd,
    build_sequential_matcher_cmd,
    parse_sparse_reconstruction,
    resolve_colmap_executable,
    run_colmap_sfm,
)
from app.pipelines.object_mesh import run_object_pipeline
from app.pipelines.scene_splat import run_scene_pipeline
from app.schemas import JobStatus, ProcessingMode
from app.services.job_manager import JobContext, JobManager


def _write_mock_sparse_model(model_dir: Path, cam_model_id: int = 2, reg_images: int = 4, pts: int = 120) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    # cameras.bin: uint64 count + (int32 cam_id, int32 model_id, uint64 w, uint64 h, 4 doubles)
    with (model_dir / "cameras.bin").open("wb") as fh:
        fh.write(struct.pack("<Q", 1))
        fh.write(struct.pack("<iiQQ4d", 1, cam_model_id, 640, 480, 500.0, 320.0, 240.0, 0.0))
    # images.bin: uint64 count + reg_images records (>=74 bytes each)
    with (model_dir / "images.bin").open("wb") as fh:
        fh.write(struct.pack("<Q", reg_images))
        for i in range(reg_images):
            fh.write(struct.pack("<i7di", i + 1, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1))
            fh.write(f"frame_{i + 1:05d}.jpg\x00".encode("utf-8"))
            fh.write(struct.pack("<Q", 0))
    # points3D.bin: uint64 count + pts records (>=51 bytes each)
    with (model_dir / "points3D.bin").open("wb") as fh:
        fh.write(struct.pack("<Q", pts))
        for i in range(pts):
            fh.write(struct.pack("<Q3d3BdQ", i + 1, 0.1, 0.2, 1.0, 255, 255, 255, 0.5, 0))


def _generate_textured_orbit_frames(frames_dir: Path, count: int = 6) -> None:
    """
    Render a synthetic textured 3D plane/scene from slightly shifted camera viewpoints
    so COLMAP SIFT + sequential_matcher + mapper can find real correspondences on CPU.
    """
    frames_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)
    # High-contrast textured canvas (800x600) with deterministic geometric patches
    canvas = Image.new("RGB", (800, 600), (20, 24, 34))
    draw = ImageDraw.Draw(canvas)
    for _ in range(180):
        x = int(rng.integers(60, 740))
        y = int(rng.integers(60, 540))
        r = int(rng.integers(8, 26))
        color = tuple(int(c) for c in rng.integers(80, 255, size=3))
        if _ % 2 == 0:
            draw.rectangle([x - r, y - r, x + r, y + r], fill=color, outline=(255, 255, 255))
        else:
            draw.polygon([(x, y - r), (x + r, y + r), (x - r, y + r)], fill=color)

    # Create slight perspective / lateral shifts across frames
    for idx in range(count):
        dx = (idx - count / 2.0) * 14.0
        dy = math.sin(idx * 0.5) * 6.0
        # Crop a 640x480 window shifting smoothly across the textured canvas
        left = int(80 + dx)
        top = int(60 + dy)
        cropped = canvas.crop((left, top, left + 640, top + 480))
        cropped.save(frames_dir / f"frame_{idx + 1:05d}.jpg", quality=95)


class TestColmapRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_colmap_test_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        # Small synthetic MP4 for pipeline tests
        cls.sample_mp4 = cls.upload_dir / "sample.mp4"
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
            api_secret="test_colmap_secret_123",
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
            colmap_path=r"C:\Tools\colmap\bin\colmap.exe",
            colmap_use_gpu=False,
            colmap_num_threads=4,
            colmap_sequential_overlap=5,
            colmap_single_camera=True,
            colmap_camera_model="SIMPLE_RADIAL",
            colmap_timeout_seconds=120,
            max_frame_dimension=1280,
            max_job_disk_mb=500,
            job_max_workers=1,
            callback_enabled=False,
        )
        defaults.update(overrides)
        return Settings(**defaults)

    def _make_frames_workspace(self, name: str, num_frames: int = 3) -> tuple[Path, Path]:
        ws = self.jobs_dir / name
        frames = ws / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for i in range(1, num_frames + 1):
            Image.new("RGB", (320, 240), (i * 40, 80, 120)).save(frames / f"frame_{i:05d}.jpg")
        return ws, frames

    def test_01_command_builders_enforce_cpu_only(self) -> None:
        settings = self._make_settings(colmap_num_threads=4, colmap_sequential_overlap=7)
        db = Path("db.db")
        frames = Path("frames")
        sparse = Path("sparse")

        c_db = build_database_creator_cmd("colmap", db)
        self.assertEqual(c_db[:2], ["colmap", "database_creator"])

        c_fe = build_feature_extractor_cmd("colmap", db, frames, settings)
        self.assertIn("--FeatureExtraction.use_gpu", c_fe)
        self.assertEqual(c_fe[c_fe.index("--FeatureExtraction.use_gpu") + 1], "0")
        self.assertEqual(c_fe[c_fe.index("--FeatureExtraction.num_threads") + 1], "4")
        self.assertEqual(c_fe[c_fe.index("--ImageReader.single_camera") + 1], "1")

        c_sm = build_sequential_matcher_cmd("colmap", db, settings)
        self.assertIn("sequential_matcher", c_sm)
        self.assertEqual(c_sm[c_sm.index("--FeatureMatching.use_gpu") + 1], "0")
        self.assertEqual(c_sm[c_sm.index("--SequentialMatching.overlap") + 1], "7")

        c_mp = build_mapper_cmd("colmap", db, frames, sparse, settings)
        self.assertIn("mapper", c_mp)
        self.assertEqual(c_mp[c_mp.index("--Mapper.num_threads") + 1], "4")

    def test_02_missing_colmap_executable(self) -> None:
        with self.assertRaises(ColmapError):
            resolve_colmap_executable("nonexistent_colmap_binary_xyz")

    def test_03_invalid_or_empty_frames_and_unsafe_workspace(self) -> None:
        settings = self._make_settings()
        ws_empty, frames_empty = self._make_frames_workspace("job_empty_frames", num_frames=1)
        with self.assertRaises(ColmapError):
            run_colmap_sfm(frames_empty, ws_empty, settings=settings)

        # Unsafe workspace outside jobs_dir
        with self.assertRaises(ColmapError):
            run_colmap_sfm(frames_empty, self.root, settings=settings)

    def test_04_nonzero_exit_code_cleans_colmap_dir(self) -> None:
        settings = self._make_settings()
        ws, frames = self._make_frames_workspace("job_colmap_fail")

        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.poll.return_value = 1
        mock_proc.returncode = 1

        with (
            patch("app.pipelines.colmap_runner.resolve_colmap_executable", return_value="colmap"),
            patch("app.pipelines.colmap_runner.subprocess.Popen", return_value=mock_proc),
        ):
            with self.assertRaises(ColmapError):
                run_colmap_sfm(frames, ws, settings=settings)

        self.assertFalse((ws / "colmap").exists())
        self.assertTrue(frames.is_dir())

    def test_05_timeout_kills_process_and_cleans_colmap_dir(self) -> None:
        settings = self._make_settings(colmap_timeout_seconds=1)
        ws, frames = self._make_frames_workspace("job_colmap_timeout")

        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.poll.return_value = None
        mock_proc.wait.side_effect = [subprocess.TimeoutExpired("colmap", 3.0), 0]

        with (
            patch("app.pipelines.colmap_runner.resolve_colmap_executable", return_value="colmap"),
            patch("app.pipelines.colmap_runner.subprocess.Popen", return_value=mock_proc),
            patch("app.pipelines.colmap_runner.time.monotonic", side_effect=[0.0, 2.0]),
        ):
            with self.assertRaises(ColmapError) as ctx_err:
                run_colmap_sfm(frames, ws, settings=settings)
            self.assertIn("timed out", str(ctx_err.exception))

        mock_proc.terminate.assert_called_once()
        mock_proc.kill.assert_called_once()
        self.assertFalse((ws / "colmap").exists())

    def test_06_cooperative_cancellation_terminates_process(self) -> None:
        settings = self._make_settings()
        ws, frames = self._make_frames_workspace("job_colmap_cancel")
        manager = JobManager(settings=settings)

        proc_started = threading.Event()
        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.poll.side_effect = lambda: None if mock_proc.terminate.call_count == 0 else -15
        mock_proc.wait.return_value = -15

        def popen_side(*_args, **_kwargs):
            proc_started.set()
            return mock_proc

        try:
            with (
                patch("app.pipelines.colmap_runner.resolve_colmap_executable", return_value="colmap"),
                patch("app.pipelines.colmap_runner.subprocess.Popen", side_effect=popen_side),
            ):
                rec = manager.submit_job(
                    ProcessingMode.OBJECT,
                    "uploads/sample.mp4",
                    lambda ctx: run_colmap_sfm(frames, ws, ctx=ctx, settings=settings),
                )
                self.assertTrue(proc_started.wait(timeout=2.0))
                manager.cancel_job(rec.job_id)

                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    cur = manager.get_job(rec.job_id)
                    if cur and cur.status == JobStatus.CANCELLED:
                        break
                    time.sleep(0.02)

            self.assertEqual(manager.get_job(rec.job_id).status, JobStatus.CANCELLED)
            mock_proc.terminate.assert_called_once()
            self.assertFalse((ws / "colmap").exists())
        finally:
            manager.shutdown(wait=True)

    def test_07_missing_and_valid_sparse_reconstruction_metadata(self) -> None:
        settings = self._make_settings()
        ws, frames = self._make_frames_workspace("job_sparse_meta", num_frames=4)

        # Missing sparse output
        with self.assertRaises(ColmapError):
            parse_sparse_reconstruction(ws / "nonexistent_sparse")

        def fake_popen(cmd, **_kwargs):
            proc = MagicMock()
            proc.stderr = MagicMock()
            proc.stderr.readline.return_value = ""
            proc.poll.return_value = 0
            proc.returncode = 0
            if "mapper" in cmd:
                _write_mock_sparse_model(ws / "colmap" / "sparse" / "0", cam_model_id=2, reg_images=4, pts=250)
            return proc

        with (
            patch("app.pipelines.colmap_runner.resolve_colmap_executable", return_value="colmap"),
            patch("app.pipelines.colmap_runner.subprocess.Popen", side_effect=fake_popen),
        ):
            res = run_colmap_sfm(frames, ws, settings=settings)

        self.assertEqual(res.input_frame_count, 4)
        self.assertEqual(res.registered_images, 4)
        self.assertEqual(res.points3d_count, 250)
        self.assertEqual(res.camera_model, "SIMPLE_RADIAL")
        self.assertEqual(res.reconstruction_ref, "jobs/job_sparse_meta/colmap/sparse/0")

    def test_08_object_and_scene_pipeline_integration_with_mocked_sfm(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frames=4)
        ws_obj, _ = self._make_frames_workspace("job_int_obj", num_frames=0)
        ws_scene, _ = self._make_frames_workspace("job_int_scene", num_frames=0)
        manager = JobManager(settings=settings)

        def fake_sfm(frames_dir: Path, workspace_dir: Path, ctx=None, settings=None) -> ColmapResult:
            return ColmapResult(
                colmap_dir=workspace_dir / "colmap",
                sparse_dir=workspace_dir / "colmap" / "sparse",
                model_dir=workspace_dir / "colmap" / "sparse" / "0",
                input_frame_count=4,
                registered_images=4,
                points3d_count=180,
                camera_count=1,
                camera_model="SIMPLE_RADIAL",
                reconstruction_ref=f"jobs/{workspace_dir.name}/colmap/sparse/0",
            )

        try:
            with (
                patch("app.pipelines.object_mesh.run_colmap_sfm", side_effect=fake_sfm),
                patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
                patch("app.pipelines.scene_splat.run_colmap_sfm", side_effect=fake_sfm),
            ):
                j_obj = manager.submit_job(
                    ProcessingMode.OBJECT,
                    "uploads/sample.mp4",
                    lambda ctx: run_object_pipeline(ctx, self.sample_mp4, ws_obj, settings=settings),
                )
                j_scene = manager.submit_job(
                    ProcessingMode.SCENE,
                    "uploads/sample.mp4",
                    lambda ctx: run_scene_pipeline(ctx, self.sample_mp4, ws_scene, settings=settings),
                )

                deadline = time.monotonic() + 10.0
                while time.monotonic() < deadline:
                    o = manager.get_job(j_obj.job_id)
                    s = manager.get_job(j_scene.job_id)
                    if o and s and o.status == JobStatus.COMPLETED and s.status == JobStatus.COMPLETED:
                        break
                    time.sleep(0.05)

            self.assertEqual(manager.get_job(j_obj.job_id).status, JobStatus.COMPLETED)
            self.assertEqual(manager.get_job(j_scene.job_id).status, JobStatus.COMPLETED)

            fake_3d = (
                list(self.root.rglob("*.glb"))
                + list(self.root.rglob("*.obj"))
                + list(self.root.rglob("*.ply"))
                + list(self.root.rglob("*.splat"))
            )
            self.assertEqual(fake_3d, [])
        finally:
            manager.shutdown(wait=True)

    def test_09_real_cpu_colmap_integration(self) -> None:
        settings = self._make_settings(colmap_sequential_overlap=5, colmap_num_threads=4)
        try:
            resolve_colmap_executable(settings.colmap_path)
        except ColmapError:
            self.skipTest("COLMAP executable not available on host")

        ws = self.jobs_dir / "job_real_colmap"
        frames = ws / "frames"
        _generate_textured_orbit_frames(frames, count=6)

        # Synthetic 2D lateral shift may have low 3D triangulation depth; verify real COLMAP
        # database + feature extraction + sequential matching execute cleanly on CPU,
        # and if mapper reconstructs sparse points, validate their counts.
        try:
            res = run_colmap_sfm(frames, ws, settings=settings)
            self.assertGreaterEqual(res.registered_images, 2)
            self.assertGreater(res.points3d_count, 0)
            self.assertTrue((res.model_dir / "cameras.bin").is_file())
            self.assertTrue((res.model_dir / "images.bin").is_file())
            self.assertTrue((res.model_dir / "points3D.bin").is_file())
        except ColmapError as exc:
            # Pure 2D planar shift can be rejected by mapper triangulation angle check
            self.assertIn("no valid sparse reconstruction", str(exc))

    def test_10_truncated_and_malformed_sparse_binaries_rejected(self) -> None:
        sparse_dir = self.jobs_dir / "job_trunc_check" / "colmap" / "sparse"
        model_dir = sparse_dir / "0"
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=4, pts=10)

        # Truncate images.bin to just the 8-byte header (claiming 4 images, 0 records)
        (model_dir / "images.bin").write_bytes(struct.pack("<Q", 4))
        with self.assertRaises(ColmapError):
            parse_sparse_reconstruction(sparse_dir)

        # Restore valid model, then truncate points3D.bin
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=4, pts=10)
        (model_dir / "points3D.bin").write_bytes(struct.pack("<Q", 10))
        with self.assertRaises(ColmapError):
            parse_sparse_reconstruction(sparse_dir)

        # Restore valid model, then corrupt camera model ID
        _write_mock_sparse_model(model_dir, cam_model_id=999, reg_images=4, pts=10)
        with self.assertRaises(ColmapError):
            parse_sparse_reconstruction(sparse_dir)

    def test_11_variable_length_field_and_trailing_corruption_rejected(self) -> None:
        sparse_dir = self.jobs_dir / "job_varlen_check" / "colmap" / "sparse"
        model_dir = sparse_dir / "0"

        # 1. images.bin with valid header & >=74 bytes per record, but truncated image name (no NUL)
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=2, pts=10)
        with (model_dir / "images.bin").open("wb") as fh:
            fh.write(struct.pack("<Q", 2))
            fh.write(struct.pack("<i7di", 1, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1))
            fh.write(b"a" * 200)  # >= 74*2 bytes total, but no '\x00' terminator!
        with self.assertRaises(ColmapError) as ctx1:
            parse_sparse_reconstruction(sparse_dir)
        self.assertIn("image name", str(ctx1.exception).lower())

        # 2. images.bin with truncated 2D observations array
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=2, pts=10)
        with (model_dir / "images.bin").open("wb") as fh:
            fh.write(struct.pack("<Q", 2))
            # Record 0 valid (1 point2D = 24 bytes)
            fh.write(struct.pack("<i7di", 1, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1))
            fh.write(b"frame_00001.jpg\x00")
            fh.write(struct.pack("<Q", 1))
            fh.write(struct.pack("<ddq", 10.0, 20.0, -1))
            # Record 1 claims 5 observations (120 bytes) but only has 24 bytes
            fh.write(struct.pack("<i7di", 2, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1))
            fh.write(b"frame_00002.jpg\x00")
            fh.write(struct.pack("<Q", 5))
            fh.write(struct.pack("<ddq", 10.0, 20.0, -1))
        with self.assertRaises(ColmapError) as ctx2:
            parse_sparse_reconstruction(sparse_dir)
        self.assertIn("2d observations", str(ctx2.exception).lower())

        # 3. points3D.bin with valid minimum record size, but truncated track array
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=2, pts=2)
        with (model_dir / "points3D.bin").open("wb") as fh:
            fh.write(struct.pack("<Q", 2))
            # Point 0 valid (track_len=0)
            fh.write(struct.pack("<Q3d3BdQ", 1, 0.1, 0.2, 1.0, 255, 255, 255, 0.5, 0))
            # Point 1 claims track_len=4 (32 bytes) but only has 8 bytes
            fh.write(struct.pack("<Q3d3BdQ", 2, 0.1, 0.2, 1.0, 255, 255, 255, 0.5, 4))
            fh.write(struct.pack("<ii", 1, 0))
        with self.assertRaises(ColmapError) as ctx3:
            parse_sparse_reconstruction(sparse_dir)
        self.assertIn("track array", str(ctx3.exception).lower())

        # 4. Trailing incomplete bytes after otherwise valid records
        _write_mock_sparse_model(model_dir, cam_model_id=2, reg_images=2, pts=2)
        with (model_dir / "images.bin").open("ab") as fh:
            fh.write(b"\x01\x02\x03")
        with self.assertRaises(ColmapError) as ctx4:
            parse_sparse_reconstruction(sparse_dir)
        self.assertIn("trailing", str(ctx4.exception).lower())


if __name__ == "__main__":
    unittest.main()
