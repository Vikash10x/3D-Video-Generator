"""Reliability, security, lifespan, and API contract audit tests for Phase 6."""

import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.schemas import JobStage, JobStatus, ProcessingMode
from app.services.job_manager import JobContext, JobManager


class TestReliabilityAndSecurityAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_audit_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        cls.secret = "audit_internal_secret_987654321"
        cls.settings = Settings(
            api_secret=cls.secret,
            upload_dir=cls.upload_dir,
            jobs_dir=cls.jobs_dir,
            output_dir=cls.outputs_dir,
            job_max_workers=1,
            callback_enabled=False,
            callback_secret="audit_callback_secret_xyz",
        )

        cls.valid_mp4 = cls.upload_dir / "audit_sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f", "lavfi", "-i", "color=c=green:s=320x240:r=15",
                "-t", "1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(cls.valid_mp4),
            ],
            check=True,
            capture_output=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def _headers(self) -> dict:
        return {"X-Internal-Token": self.secret}

    def test_01_lifespan_initializes_and_shuts_down_executor(self) -> None:
        with TestClient(app) as client:
            manager = getattr(app.state, "job_manager", None)
            self.assertIsInstance(manager, JobManager)
            self.assertFalse(manager._executor._shutdown)
            r = client.get("/health")
            self.assertEqual(r.status_code, 200)
            health = r.json()
            self.assertEqual(health["compute_mode"], "cpu")
            self.assertFalse(health["gpu_enabled"])
            self.assertIn("not_implemented", health["pipelines"]["object_mesh"])
            self.assertIn("not_implemented", health["pipelines"]["scene_splat"])

        self.assertTrue(manager._executor._shutdown)

    def test_02_missing_api_secret_returns_503(self) -> None:
        unconfigured = Settings(
            api_secret=None,
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
        )
        client = TestClient(app)
        with patch("app.utils.internal_auth.get_settings", return_value=unconfigured):
            for method, path, body in [
                ("POST", "/videos/inspect", {"file_path": "uploads/audit_sample.mp4"}),
                ("POST", "/process/object", {"file_path": "uploads/audit_sample.mp4"}),
                ("POST", "/process/scene", {"file_path": "uploads/audit_sample.mp4"}),
                ("GET", "/jobs/job_1234", None),
                ("POST", "/jobs/job_1234/cancel", None),
            ]:
                r = client.request(method, path, headers=self._headers(), json=body)
                self.assertEqual(r.status_code, 503, f"Expected 503 for {method} {path}")

    def test_03_no_progress_updates_after_terminal_state(self) -> None:
        manager = JobManager(settings=self.settings)
        done_event = threading.Event()

        def worker(ctx: JobContext) -> None:
            ctx.update_stage(JobStage.VALIDATING, 50)
            done_event.set()

        try:
            rec = manager.submit_job(ProcessingMode.OBJECT, "uploads/audit_sample.mp4", worker)
            self.assertTrue(done_event.wait(timeout=2.0))
            # Wait briefly until terminal COMPLETED state is recorded
            for _ in range(50):
                cur = manager.get_job(rec.job_id)
                if cur and cur.status == JobStatus.COMPLETED:
                    break
                threading.Event().wait(0.01)

            with self.assertRaises(ValueError):
                manager.update_progress(rec.job_id, JobStage.RECONSTRUCTING, 100)
        finally:
            manager.shutdown(wait=True)

    def test_04_workspace_creation_failure_returns_safe_500(self) -> None:
        manager = JobManager(settings=self.settings)
        app.state.job_manager = manager
        client = TestClient(app)
        try:
            with (
                patch("app.utils.internal_auth.get_settings", return_value=self.settings),
                patch("app.routers.jobs.get_settings", return_value=self.settings),
                patch("pathlib.Path.mkdir", side_effect=OSError("Simulated disk full")),
            ):
                r = client.post(
                    "/process/object",
                    headers=self._headers(),
                    json={"file_path": "uploads/audit_sample.mp4"},
                )
                self.assertEqual(r.status_code, 500)
                self.assertEqual(r.json()["detail"], "Failed to initialize job workspace.")
                self.assertNotIn(str(self.root), r.text)
                self.assertNotIn("Traceback", r.text)
        finally:
            manager.shutdown(wait=True)

    def test_05_malformed_ffprobe_output_returns_502(self) -> None:
        client = TestClient(app)
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.communicate = AsyncMock(return_value=(b"not-json-output", b""))

        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)),
        ):
            r = client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/audit_sample.mp4"},
            )
            self.assertEqual(r.status_code, 502)
            self.assertEqual(r.json()["detail"], "Malformed metadata output from FFprobe.")

    def test_06_multiple_queued_jobs_single_worker_deterministic(self) -> None:
        manager = JobManager(settings=self.settings)
        lock = threading.Lock()
        active = 0
        max_active = 0
        order = []
        all_done = threading.Event()

        def make_worker(idx: int):
            def worker(ctx: JobContext) -> None:
                nonlocal active, max_active
                with lock:
                    active += 1
                    max_active = max(max_active, active)
                    order.append(idx)
                ctx.update_stage(JobStage.VALIDATING, 50)
                with lock:
                    active -= 1
                    if len(order) == 3:
                        all_done.set()

            return worker

        try:
            jobs = [
                manager.submit_job(
                    ProcessingMode.OBJECT if i % 2 == 0 else ProcessingMode.SCENE,
                    "uploads/audit_sample.mp4",
                    make_worker(i),
                )
                for i in range(3)
            ]
            self.assertTrue(all_done.wait(timeout=3.0))
            self.assertEqual(max_active, 1)
            self.assertEqual(order, [0, 1, 2])
            for j in jobs:
                # Ensure all reach COMPLETED
                for _ in range(50):
                    cur = manager.get_job(j.job_id)
                    if cur and cur.status == JobStatus.COMPLETED:
                        break
                    threading.Event().wait(0.01)
                self.assertEqual(manager.get_job(j.job_id).status, JobStatus.COMPLETED)
        finally:
            manager.shutdown(wait=True)

    def test_07_no_secrets_or_absolute_paths_in_responses(self) -> None:
        manager = JobManager(settings=self.settings)
        app.state.job_manager = manager
        client = TestClient(app)
        try:
            with (
                patch("app.utils.internal_auth.get_settings", return_value=self.settings),
                patch("app.routers.jobs.get_settings", return_value=self.settings),
                patch("app.routers.videos.get_settings", return_value=self.settings),
                patch("app.pipelines.object_mesh.run_colmap_sfm"),
                patch("app.pipelines.object_mesh.reconstruct_object_mesh"),
            ):
                r_ins = client.post(
                    "/videos/inspect",
                    headers=self._headers(),
                    json={"file_path": "uploads/audit_sample.mp4"},
                )
                r_sub = client.post(
                    "/process/object",
                    headers=self._headers(),
                    json={"file_path": "uploads/audit_sample.mp4"},
                )
                job_id = r_sub.json()["job_id"]
                r_get = client.get(f"/jobs/{job_id}", headers=self._headers())

                for resp in (r_ins, r_sub, r_get):
                    self.assertNotIn(str(self.root), resp.text)
                    self.assertNotIn(self.secret, resp.text)
                    self.assertNotIn(self.settings.callback_secret, resp.text)
        finally:
            manager.shutdown(wait=True)


if __name__ == "__main__":
    unittest.main()
