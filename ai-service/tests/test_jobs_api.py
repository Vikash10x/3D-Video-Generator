"""Integration tests for FastAPI job submission, status, cancellation, and pipeline separation."""

import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.schemas import JobStage
from app.services.job_manager import JobContext, JobManager


class TestJobsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_jobs_api_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        cls.secret = "jobs_api_test_secret_123456"
        cls.settings = Settings(
            api_secret=cls.secret,
            upload_dir=cls.upload_dir,
            jobs_dir=cls.jobs_dir,
            output_dir=cls.outputs_dir,
            job_max_workers=1,
            callback_enabled=False,
        )

        # Synthetic valid MP4
        cls.valid_mp4 = cls.upload_dir / "sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f", "lavfi", "-i", "color=c=purple:s=320x240:r=15",
                "-t", "1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(cls.valid_mp4),
            ],
            check=True,
            capture_output=True,
        )

        # Corrupted MP4
        cls.corrupted_mp4 = cls.upload_dir / "corrupted.mp4"
        cls.corrupted_mp4.write_bytes(b"corrupted video bytes")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def setUp(self) -> None:
        self.manager = JobManager(settings=self.settings)
        app.state.job_manager = self.manager
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.manager.shutdown(wait=True)

    def _headers(self) -> dict:
        return {"X-Internal-Token": self.secret}

    def _wait_terminal(self, job_id: str, timeout: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            while time.monotonic() < deadline:
                r = self.client.get(f"/jobs/{job_id}", headers=self._headers())
                self.assertEqual(r.status_code, 200)
                data = r.json()
                if data["status"] in {"completed", "failed", "cancelled"}:
                    return data
                time.sleep(0.02)
        self.fail(f"Job {job_id} did not reach terminal state")

    def test_01_missing_authentication(self) -> None:
        with patch("app.utils.internal_auth.get_settings", return_value=self.settings):
            self.assertEqual(
                self.client.post("/process/object", json={"file_path": "uploads/sample.mp4"}).status_code,
                401,
            )
            self.assertEqual(
                self.client.post("/process/scene", json={"file_path": "uploads/sample.mp4"}).status_code,
                401,
            )
            self.assertEqual(self.client.get("/jobs/job_1234").status_code, 401)
            self.assertEqual(self.client.post("/jobs/job_1234/cancel").status_code, 401)

    def test_02_invalid_video_ref_missing_file_and_corrupted(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            # Path traversal
            r_trav = self.client.post(
                "/process/object",
                headers=self._headers(),
                json={"file_path": "../secret.mp4"},
            )
            self.assertEqual(r_trav.status_code, 400)

            # Missing file
            r_miss = self.client.post(
                "/process/object",
                headers=self._headers(),
                json={"file_path": "uploads/does_not_exist.mp4"},
            )
            self.assertEqual(r_miss.status_code, 404)

            # FFprobe validation failure
            r_bad = self.client.post(
                "/process/scene",
                headers=self._headers(),
                json={"file_path": "uploads/corrupted.mp4"},
            )
            self.assertEqual(r_bad.status_code, 422)

    def test_03_object_and_scene_submission_and_no_fake_outputs(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            r_obj = self.client.post(
                "/process/object",
                headers=self._headers(),
                json={"file_path": "uploads/sample.mp4", "project_id": "proj_obj", "user_id": "u_1"},
            )
            self.assertEqual(r_obj.status_code, 202, r_obj.text)
            obj_data = r_obj.json()
            self.assertEqual(obj_data["processing_mode"], "object")
            self.assertTrue(obj_data["workspace_ref"].startswith("jobs/"))
            self.assertNotIn(str(self.root), r_obj.text)

            r_scene = self.client.post(
                "/process/scene",
                headers=self._headers(),
                json={"file_path": "uploads/sample.mp4", "project_id": "proj_scene", "user_id": "u_1"},
            )
            self.assertEqual(r_scene.status_code, 202, r_scene.text)
            scene_data = r_scene.json()
            self.assertEqual(scene_data["processing_mode"], "scene")

        obj_final = self._wait_terminal(obj_data["job_id"])
        scene_final = self._wait_terminal(scene_data["job_id"])
        self.assertEqual(obj_final["status"], "completed")
        self.assertEqual(scene_final["status"], "completed")

        # Verify workspaces were created inside jobs_dir and NO fake 3D files exist
        self.assertTrue((self.jobs_dir / obj_data["job_id"]).is_dir())
        self.assertTrue((self.jobs_dir / scene_data["job_id"]).is_dir())
        fake_3d = list(self.root.rglob("*.glb")) + list(self.root.rglob("*.obj")) + list(
            self.root.rglob("*.ply")
        ) + list(self.root.rglob("*.splat"))
        self.assertEqual(fake_3d, [], f"No fake 3D outputs should exist, found: {fake_3d}")

    def test_04_unknown_and_invalid_job_id(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            self.assertEqual(
                self.client.get("/jobs/job_does_not_exist", headers=self._headers()).status_code,
                404,
            )
            self.assertEqual(
                self.client.post("/jobs/job_does_not_exist/cancel", headers=self._headers()).status_code,
                404,
            )
            self.assertEqual(
                self.client.get("/jobs/bad$id!", headers=self._headers()).status_code,
                400,
            )

    def test_05_queued_and_running_and_completed_cancellation(self) -> None:
        stage1_hit = threading.Event()
        release_worker = threading.Event()

        def slow_object_worker(ctx: JobContext, _vp: Path, _ws: Path, **_kwargs) -> None:
            ctx.update_stage(JobStage.VALIDATING, 20)
            stage1_hit.set()
            release_worker.wait(timeout=3.0)
            ctx.update_stage(JobStage.EXTRACTING_FRAMES, 50)

        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.routers.jobs.run_object_pipeline", side_effect=slow_object_worker),
        ):
            r1 = self.client.post(
                "/process/object",
                headers=self._headers(),
                json={"file_path": "uploads/sample.mp4"},
            )
            self.assertEqual(r1.status_code, 202)
            job1_id = r1.json()["job_id"]
            self.assertTrue(stage1_hit.wait(timeout=2.0))

            # Queue second job while job1 is running
            r2 = self.client.post(
                "/process/scene",
                headers=self._headers(),
                json={"file_path": "uploads/sample.mp4"},
            )
            self.assertEqual(r2.status_code, 202)
            job2_id = r2.json()["job_id"]

            # Cancel queued job2
            c2 = self.client.post(f"/jobs/{job2_id}/cancel", headers=self._headers())
            self.assertEqual(c2.status_code, 200)
            self.assertEqual(c2.json()["status"], "cancelled")

            # Cancel running job1 cooperatively
            c1 = self.client.post(f"/jobs/{job1_id}/cancel", headers=self._headers())
            self.assertEqual(c1.status_code, 200)
            self.assertTrue(c1.json()["cancel_requested"])
            release_worker.set()

        final1 = self._wait_terminal(job1_id)
        self.assertEqual(final1["status"], "cancelled")

        # Test cancelling an already-completed job
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            r3 = self.client.post(
                "/process/object",
                headers=self._headers(),
                json={"file_path": "uploads/sample.mp4"},
            )
            job3_id = r3.json()["job_id"]

        final3 = self._wait_terminal(job3_id)
        self.assertEqual(final3["status"], "completed")

        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.jobs.get_settings", return_value=self.settings),
            patch("app.pipelines.object_mesh.run_colmap_sfm"),
            patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            patch("app.pipelines.scene_splat.run_colmap_sfm"),
        ):
            c3 = self.client.post(f"/jobs/{job3_id}/cancel", headers=self._headers())
            self.assertEqual(c3.status_code, 200)
            self.assertEqual(c3.json()["status"], "completed")
            self.assertIn("already completed", c3.json()["message"])

        # Original sample video must never be deleted on cancel
        self.assertTrue(self.valid_mp4.is_file())


if __name__ == "__main__":
    unittest.main()
