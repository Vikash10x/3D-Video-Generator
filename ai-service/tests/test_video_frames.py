"""Comprehensive tests for CPU-first FFmpeg frame extraction and pipeline integration."""

import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from app.config import Settings
from app.pipelines.object_mesh import run_object_pipeline
from app.pipelines.scene_splat import run_scene_pipeline
from app.pipelines.video_frames import FrameExtractionError, extract_frames
from app.schemas import JobStatus, ProcessingMode
from app.services.job_manager import JobCancelledError, JobContext, JobManager


def _make_synthetic_video(path: Path, width: int, height: int, duration_sec: int, fps: int = 10) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f", "lavfi",
            "-i", f"testsrc=size={width}x{height}:rate={fps}",
            "-t", str(duration_sec),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


class TestVideoFrameExtraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_frames_test_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        # Synthetic test videos
        cls.small_mp4 = cls.upload_dir / "small_320x240.mp4"
        _make_synthetic_video(cls.small_mp4, 320, 240, duration_sec=3, fps=10)

        cls.landscape_hd = cls.upload_dir / "landscape_1920x1080.mp4"
        _make_synthetic_video(cls.landscape_hd, 1920, 1080, duration_sec=1, fps=4)

        cls.portrait_hd = cls.upload_dir / "portrait_1080x1920.mp4"
        _make_synthetic_video(cls.portrait_hd, 1080, 1920, duration_sec=1, fps=4)

        cls.corrupted_mp4 = cls.upload_dir / "corrupted.mp4"
        cls.corrupted_mp4.write_bytes(b"corrupted video payload 12345")

        cls.outside_mp4 = cls.root / "outside.mp4"
        cls.outside_mp4.write_bytes(b"outside")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        defaults = dict(
            api_secret="test_secret_frames_1234",
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
            frame_extraction_fps=2.0,
            max_frames=120,
            max_frame_dimension=1280,
            frame_image_format="jpg",
            frame_jpeg_quality=2,
            ffmpeg_timeout_seconds=120,
            max_job_disk_mb=500,
            job_max_workers=1,
            callback_enabled=False,
        )
        defaults.update(overrides)
        return Settings(**defaults)

    def _make_workspace(self, name: str) -> Path:
        ws = self.jobs_dir / name
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    def test_01_config_validation_rejects_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            self._make_settings(frame_extraction_fps=0)
        with self.assertRaises(ValueError):
            self._make_settings(max_frames=-1)
        with self.assertRaises(ValueError):
            self._make_settings(max_frame_dimension=0)
        with self.assertRaises(ValueError):
            self._make_settings(ffmpeg_timeout_seconds=0)
        with self.assertRaises(ValueError):
            self._make_settings(max_job_disk_mb=0)
        with self.assertRaises(ValueError):
            self._make_settings(frame_image_format="bmp")

    def test_02_valid_extraction_sequential_names_fps_and_no_upscale(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frames=20, max_frame_dimension=1280)
        ws = self._make_workspace("job_valid_seq")

        res = extract_frames(self.small_mp4, ws, settings=settings)
        # 3s video at 2fps -> ~6 frames
        self.assertGreaterEqual(res.frame_count, 5)
        self.assertLessEqual(res.frame_count, 7)
        self.assertEqual(res.frame_files[0], "frame_00001.jpg")
        self.assertEqual(res.frame_files[1], "frame_00002.jpg")
        self.assertGreater(res.total_size_bytes, 0)

        with Image.open(res.frames_dir / res.frame_files[0]) as img:
            # 320x240 must NOT be upscaled to 1280
            self.assertEqual(img.size, (320, 240))

    def test_03_max_frames_cap_enforced(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frames=3)
        ws = self._make_workspace("job_max_cap")

        res = extract_frames(self.small_mp4, ws, settings=settings)
        self.assertEqual(res.frame_count, 3)
        self.assertEqual(res.frame_files, ["frame_00001.jpg", "frame_00002.jpg", "frame_00003.jpg"])

    def test_04_landscape_scaling_preserves_aspect_ratio(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frame_dimension=1280)
        ws = self._make_workspace("job_landscape")

        res = extract_frames(self.landscape_hd, ws, settings=settings)
        self.assertGreaterEqual(res.frame_count, 1)
        with Image.open(res.frames_dir / res.frame_files[0]) as img:
            self.assertEqual(img.size, (1280, 720))

    def test_05_portrait_scaling_respects_height_limit(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frame_dimension=1280)
        ws = self._make_workspace("job_portrait")

        res = extract_frames(self.portrait_hd, ws, settings=settings)
        self.assertGreaterEqual(res.frame_count, 1)
        with Image.open(res.frames_dir / res.frame_files[0]) as img:
            self.assertEqual(img.size, (720, 1280))

    def test_06_cancellation_terminates_process_and_cleans_partial_frames(self) -> None:
        settings = self._make_settings()
        ws = self._make_workspace("job_cancel_proc")
        manager = JobManager(settings=settings)

        proc_started = threading.Event()
        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.returncode = None

        def poll_side_effect():
            return None if mock_proc.terminate.call_count == 0 else -15

        mock_proc.poll.side_effect = poll_side_effect
        mock_proc.wait.return_value = -15

        def popen_side_effect(*_args, **_kwargs):
            # Create a partial frame file to verify cleanup
            frames_dir = ws / "frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            (frames_dir / "frame_00001.jpg").write_bytes(b"partial")
            proc_started.set()
            return mock_proc

        def worker(ctx: JobContext) -> None:
            extract_frames(self.small_mp4, ws, ctx=ctx, settings=settings)

        try:
            with patch("app.pipelines.video_frames.subprocess.Popen", side_effect=popen_side_effect):
                rec = manager.submit_job(ProcessingMode.OBJECT, "uploads/small_320x240.mp4", worker)
                self.assertTrue(proc_started.wait(timeout=2.0))
                manager.cancel_job(rec.job_id)

                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    cur = manager.get_job(rec.job_id)
                    if cur and cur.status == JobStatus.CANCELLED:
                        break
                    time.sleep(0.02)

            final = manager.get_job(rec.job_id)
            self.assertEqual(final.status, JobStatus.CANCELLED)
            mock_proc.terminate.assert_called_once()
            self.assertFalse((ws / "frames").exists())
            self.assertTrue(self.small_mp4.is_file())
        finally:
            manager.shutdown(wait=True)

    def test_07_timeout_kills_process_and_cleans_partial_frames(self) -> None:
        settings = self._make_settings(ffmpeg_timeout_seconds=1)
        ws = self._make_workspace("job_timeout")

        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.poll.return_value = None
        mock_proc.wait.side_effect = [subprocess.TimeoutExpired("ffmpeg", 3.0), 0]

        def popen_side_effect(*_args, **_kwargs):
            frames_dir = ws / "frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            (frames_dir / "frame_00001.jpg").write_bytes(b"partial")
            return mock_proc

        with (
            patch("app.pipelines.video_frames.subprocess.Popen", side_effect=popen_side_effect),
            patch("app.pipelines.video_frames.time.monotonic", side_effect=[0.0, 2.0]),
        ):
            with self.assertRaises(FrameExtractionError) as ctx_err:
                extract_frames(self.small_mp4, ws, settings=settings)
            self.assertIn("timed out", str(ctx_err.exception))

        mock_proc.terminate.assert_called_once()
        mock_proc.kill.assert_called_once()
        self.assertFalse((ws / "frames").exists())
        self.assertTrue(self.small_mp4.is_file())

    def test_08_missing_ffmpeg_executable(self) -> None:
        settings = self._make_settings(ffmpeg_path="nonexistent_ffmpeg_binary_xyz")
        ws = self._make_workspace("job_no_ffmpeg")
        with self.assertRaises(FrameExtractionError) as ctx_err:
            extract_frames(self.small_mp4, ws, settings=settings)
        self.assertIn("not found", str(ctx_err.exception))
        self.assertFalse((ws / "frames").exists())

    def test_09_corrupted_input_cleans_frames(self) -> None:
        settings = self._make_settings()
        ws = self._make_workspace("job_corrupt")
        with self.assertRaises(FrameExtractionError):
            extract_frames(self.corrupted_mp4, ws, settings=settings)
        self.assertFalse((ws / "frames").exists())
        self.assertTrue(self.corrupted_mp4.is_file())

    def test_10_disk_limit_enforcement(self) -> None:
        settings = self._make_settings(max_job_disk_mb=1)
        ws = self._make_workspace("job_disk_limit")

        mock_proc = MagicMock()
        mock_proc.stderr = MagicMock()
        mock_proc.stderr.readline.return_value = ""
        mock_proc.poll.return_value = None
        mock_proc.wait.return_value = -15

        def popen_side_effect(*_args, **_kwargs):
            frames_dir = ws / "frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            # Write > 1 MB to trigger disk limit
            (frames_dir / "frame_00001.jpg").write_bytes(b"x" * (1024 * 1024 + 10))
            return mock_proc

        with patch("app.pipelines.video_frames.subprocess.Popen", side_effect=popen_side_effect):
            with self.assertRaises(FrameExtractionError) as ctx_err:
                extract_frames(self.small_mp4, ws, settings=settings)
            self.assertIn("disk limit", str(ctx_err.exception))

        mock_proc.terminate.assert_called_once()
        self.assertFalse((ws / "frames").exists())

    def test_11_invalid_input_and_workspace_isolation(self) -> None:
        settings = self._make_settings()
        ws1 = self._make_workspace("job_iso_1")
        ws2 = self._make_workspace("job_iso_2")

        with self.assertRaises(FrameExtractionError):
            extract_frames(self.outside_mp4, ws1, settings=settings)
        with self.assertRaises(FrameExtractionError):
            extract_frames(self.small_mp4, self.root, settings=settings)

        r1 = extract_frames(self.small_mp4, ws1, settings=settings)
        r2 = extract_frames(self.small_mp4, ws2, settings=settings)
        self.assertNotEqual(r1.frames_dir, r2.frames_dir)
        self.assertTrue(r1.frames_dir.is_dir())
        self.assertTrue(r2.frames_dir.is_dir())

    def test_12_object_and_scene_pipeline_integration_and_no_fake_3d(self) -> None:
        settings = self._make_settings(frame_extraction_fps=2.0, max_frames=4)
        ws_obj = self._make_workspace("job_pipe_obj")
        ws_scene = self._make_workspace("job_pipe_scene")
        manager = JobManager(settings=settings)

        try:
            with (
                patch("app.pipelines.object_mesh.run_colmap_sfm"),
                patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
                patch("app.pipelines.scene_splat.run_colmap_sfm"),
            ):
                j_obj = manager.submit_job(
                    ProcessingMode.OBJECT,
                    "uploads/small_320x240.mp4",
                    lambda ctx: run_object_pipeline(ctx, self.small_mp4, ws_obj, settings=settings),
                )
                j_scene = manager.submit_job(
                    ProcessingMode.SCENE,
                    "uploads/small_320x240.mp4",
                    lambda ctx: run_scene_pipeline(ctx, self.small_mp4, ws_scene, settings=settings),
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
            self.assertTrue((ws_obj / "frames" / "frame_00001.jpg").is_file())
            self.assertTrue((ws_scene / "frames" / "frame_00001.jpg").is_file())

            fake_3d = (
                list(self.root.rglob("*.glb"))
                + list(self.root.rglob("*.obj"))
                + list(self.root.rglob("*.ply"))
                + list(self.root.rglob("*.splat"))
            )
            self.assertEqual(fake_3d, [])
        finally:
            manager.shutdown(wait=True)


if __name__ == "__main__":
    unittest.main()
