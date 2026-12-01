"""Tests for the asynchronous background JobManager."""

import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.config import Settings
from app.schemas import JobStage, JobStatus, ProcessingMode
from app.services.job_manager import JobContext, JobManager


class TestJobManager(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            api_secret="test_secret_1234567890",
            job_max_workers=1,
            callback_enabled=False,
            callback_url=None,
        )
        self.manager = JobManager(settings=self.settings)

    def tearDown(self) -> None:
        self.manager.shutdown(wait=True)

    def _wait_for_terminal(self, job_id: str, timeout: float = 5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rec = self.manager.get_job(job_id)
            if rec and rec.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                return rec
            time.sleep(0.02)
        self.fail(f"Timed out waiting for job {job_id} to reach terminal state")

    def test_01_job_creation_and_completion(self) -> None:
        started_event = threading.Event()
        proceed_event = threading.Event()

        def worker(ctx: JobContext) -> None:
            started_event.set()
            proceed_event.wait(timeout=2.0)
            ctx.update_stage(JobStage.VALIDATING, 25)
            ctx.update_stage(JobStage.EXTRACTING_FRAMES, 60)

        rec = self.manager.submit_job(
            processing_mode=ProcessingMode.OBJECT,
            input_video_ref="uploads/shoe.mp4",
            worker_fn=worker,
            project_id="proj_1",
            user_id="user_1",
        )
        self.assertEqual(rec.status, JobStatus.QUEUED)
        self.assertEqual(rec.current_stage, JobStage.QUEUED)
        self.assertEqual(rec.progress, 0)
        self.assertEqual(rec.project_id, "proj_1")
        self.assertEqual(rec.user_id, "user_1")

        self.assertTrue(started_event.wait(timeout=2.0))
        running = self.manager.get_job(rec.job_id)
        self.assertIsNotNone(running)
        self.assertEqual(running.status, JobStatus.RUNNING)
        self.assertIsNotNone(running.started_at)

        proceed_event.set()
        done = self._wait_for_terminal(rec.job_id)
        self.assertEqual(done.status, JobStatus.COMPLETED)
        self.assertEqual(done.current_stage, JobStage.COMPLETED)
        self.assertEqual(done.progress, 100)
        self.assertIsNotNone(done.completed_at)
        self.assertIsNone(done.error_message)

    def test_02_failed_job(self) -> None:
        def failing_worker(ctx: JobContext) -> None:
            ctx.update_stage(JobStage.VALIDATING, 15)
            raise RuntimeError("Simulated validation failure")

        rec = self.manager.submit_job(
            processing_mode=ProcessingMode.SCENE,
            input_video_ref="uploads/corrupt.mp4",
            worker_fn=failing_worker,
        )
        failed = self._wait_for_terminal(rec.job_id)
        self.assertEqual(failed.status, JobStatus.FAILED)
        self.assertEqual(failed.error_message, "Simulated validation failure")
        self.assertIsNotNone(failed.completed_at)

    def test_03_queued_job_cancellation(self) -> None:
        blocker = threading.Event()
        job1_started = threading.Event()
        job2_ran = threading.Event()

        def blocking_worker(_ctx: JobContext) -> None:
            job1_started.set()
            blocker.wait(timeout=3.0)

        def second_worker(_ctx: JobContext) -> None:
            job2_ran.set()

        job1 = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/a.mp4", blocking_worker)
        self.assertTrue(job1_started.wait(timeout=2.0))

        job2 = self.manager.submit_job(ProcessingMode.SCENE, "uploads/b.mp4", second_worker)
        cancelled = self.manager.cancel_job(job2.job_id)
        self.assertIsNotNone(cancelled)
        self.assertEqual(cancelled.status, JobStatus.CANCELLED)
        self.assertTrue(cancelled.cancel_requested)

        blocker.set()
        self._wait_for_terminal(job1.job_id)
        self.assertFalse(job2_ran.is_set())

    def test_04_running_job_cooperative_cancellation(self) -> None:
        stage1_done = threading.Event()
        allow_stage2 = threading.Event()

        def cancellable_worker(ctx: JobContext) -> None:
            ctx.update_stage(JobStage.VALIDATING, 20)
            stage1_done.set()
            allow_stage2.wait(timeout=2.0)
            ctx.update_stage(JobStage.EXTRACTING_FRAMES, 50)

        rec = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/c.mp4", cancellable_worker)
        self.assertTrue(stage1_done.wait(timeout=2.0))

        req = self.manager.cancel_job(rec.job_id)
        self.assertIsNotNone(req)
        self.assertTrue(req.cancel_requested)

        allow_stage2.set()
        final = self._wait_for_terminal(rec.job_id)
        self.assertEqual(final.status, JobStatus.CANCELLED)
        self.assertEqual(final.progress, 20)

    def test_05_progress_bounds_and_monotonicity(self) -> None:
        errors = []

        def worker(ctx: JobContext) -> None:
            ctx.update_stage(JobStage.VALIDATING, 40)
            for bad in (-5, 101, 30):
                try:
                    ctx.update_stage(JobStage.EXTRACTING_FRAMES, bad)
                except ValueError as exc:
                    errors.append(str(exc))

        rec = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/d.mp4", worker)
        done = self._wait_for_terminal(rec.job_id)
        self.assertEqual(done.status, JobStatus.COMPLETED)
        self.assertEqual(len(errors), 3)

    def test_06_single_worker_concurrency(self) -> None:
        active_count = 0
        max_seen_concurrent = 0
        count_lock = threading.Lock()

        def worker(ctx: JobContext) -> None:
            nonlocal active_count, max_seen_concurrent
            with count_lock:
                active_count += 1
                max_seen_concurrent = max(max_seen_concurrent, active_count)
            time.sleep(0.08)
            ctx.update_stage(JobStage.VALIDATING, 50)
            with count_lock:
                active_count -= 1

        j1 = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/1.mp4", worker)
        j2 = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/2.mp4", worker)
        self._wait_for_terminal(j1.job_id)
        self._wait_for_terminal(j2.job_id)
        self.assertEqual(max_seen_concurrent, 1)

    def test_07_callback_disabled_does_not_call_httpx(self) -> None:
        with patch("app.services.job_manager.httpx.Client") as mock_client:
            rec = self.manager.submit_job(
                ProcessingMode.OBJECT,
                "uploads/e.mp4",
                lambda ctx: ctx.update_stage(JobStage.VALIDATING, 50),
            )
            done = self._wait_for_terminal(rec.job_id)
            self.assertEqual(done.status, JobStatus.COMPLETED)
            mock_client.assert_not_called()

    def test_08_callback_failure_does_not_crash_worker(self) -> None:
        cb_settings = Settings(
            api_secret="test_secret",
            job_max_workers=1,
            callback_enabled=True,
            callback_url="http://127.0.0.1:39999/internal/job-status",
            callback_secret="cb_secret_should_not_leak",
            callback_timeout_seconds=1.0,
        )
        cb_manager = JobManager(settings=cb_settings)
        try:
            mock_instance = MagicMock()
            mock_instance.__enter__.return_value = mock_instance
            mock_instance.post.side_effect = httpx.ConnectError("Connection refused")

            with patch("app.services.job_manager.httpx.Client", return_value=mock_instance):
                rec = cb_manager.submit_job(
                    ProcessingMode.SCENE,
                    "uploads/f.mp4",
                    lambda ctx: ctx.update_stage(JobStage.VALIDATING, 40),
                )
                deadline = time.monotonic() + 5.0
                done = None
                while time.monotonic() < deadline:
                    cur = cb_manager.get_job(rec.job_id)
                    if cur and cur.status == JobStatus.COMPLETED:
                        done = cur
                        break
                    time.sleep(0.02)

                self.assertIsNotNone(done)
                self.assertEqual(done.status, JobStatus.COMPLETED)
                self.assertGreaterEqual(mock_instance.post.call_count, 2)
        finally:
            cb_manager.shutdown(wait=True)

    def test_09_thread_safe_concurrent_reads(self) -> None:
        def worker(ctx: JobContext) -> None:
            for pct in range(10, 100, 10):
                ctx.update_stage(JobStage.RECONSTRUCTING, pct)
                time.sleep(0.01)

        rec = self.manager.submit_job(ProcessingMode.OBJECT, "uploads/g.mp4", worker)
        last_progress = 0
        while True:
            cur = self.manager.get_job(rec.job_id)
            self.assertIsNotNone(cur)
            self.assertGreaterEqual(cur.progress, last_progress)
            last_progress = cur.progress
            if cur.status == JobStatus.COMPLETED:
                break
            time.sleep(0.005)


if __name__ == "__main__":
    unittest.main()
