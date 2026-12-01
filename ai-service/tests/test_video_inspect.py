"""Tests for path safety, FFprobe metadata extraction, and POST /videos/inspect."""

import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


class TestVideoInspection(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="v2r_ai_test_")
        cls.root = Path(cls.temp_dir.name)
        cls.upload_dir = cls.root / "uploads"
        cls.jobs_dir = cls.root / "jobs"
        cls.outputs_dir = cls.root / "outputs"
        cls.upload_dir.mkdir(parents=True, exist_ok=True)
        cls.jobs_dir.mkdir(parents=True, exist_ok=True)
        cls.outputs_dir.mkdir(parents=True, exist_ok=True)

        cls.secret = "test_internal_secret_value_12345"
        cls.settings = Settings(
            api_secret=cls.secret,
            upload_dir=cls.upload_dir,
            jobs_dir=cls.jobs_dir,
            output_dir=cls.outputs_dir,
            max_upload_size_mb=500,
        )

        # 1. Valid synthetic MP4 (video + audio)
        cls.valid_mp4 = cls.upload_dir / "valid_sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=320x240:r=15",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                "-t", "1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(cls.valid_mp4),
            ],
            check=True,
            capture_output=True,
        )

        # 2. Audio-only MP4 (missing video stream)
        cls.audio_only_mp4 = cls.upload_dir / "audio_only.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                "-t", "1",
                "-c:a", "aac",
                str(cls.audio_only_mp4),
            ],
            check=True,
            capture_output=True,
        )

        # 3. Corrupted MP4
        cls.corrupted_mp4 = cls.upload_dir / "corrupted.mp4"
        cls.corrupted_mp4.write_bytes(b"not a real mp4 file content 1234567890")

        # 4. Empty MP4
        cls.empty_mp4 = cls.upload_dir / "empty.mp4"
        cls.empty_mp4.write_bytes(b"")

        # 5. Unsupported extension
        cls.unsupported_txt = cls.upload_dir / "notes.txt"
        cls.unsupported_txt.write_text("hello", encoding="utf-8")

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_dir.cleanup()

    def _headers(self, token: str | None = None) -> dict:
        return {"X-Internal-Token": token if token is not None else self.secret}

    def test_01_auth_required(self) -> None:
        with patch("app.utils.internal_auth.get_settings", return_value=self.settings):
            r = self.client.post("/videos/inspect", json={"file_path": "uploads/valid_sample.mp4"})
            self.assertEqual(r.status_code, 401)

            r_bad = self.client.post(
                "/videos/inspect",
                headers=self._headers("wrong-secret"),
                json={"file_path": "uploads/valid_sample.mp4"},
            )
            self.assertEqual(r_bad.status_code, 401)

    def test_02_valid_synthetic_mp4(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/valid_sample.mp4"},
            )
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertTrue(body["valid"])
            self.assertEqual(body["file_ref"], "uploads/valid_sample.mp4")
            self.assertEqual(body["metadata"]["codec"], "h264")
            self.assertEqual(body["metadata"]["width"], 320)
            self.assertEqual(body["metadata"]["height"], 240)
            self.assertGreater(body["metadata"]["duration_seconds"], 0)
            self.assertIsNotNone(body["metadata"]["audio"])
            self.assertEqual(body["metadata"]["audio"]["codec"], "aac")

    def test_03_corrupted_video(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/corrupted.mp4"},
            )
            self.assertEqual(r.status_code, 422)

    def test_04_empty_file(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/empty.mp4"},
            )
            self.assertEqual(r.status_code, 400)

    def test_05_unsupported_extension(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/notes.txt"},
            )
            self.assertEqual(r.status_code, 400)

    def test_06_missing_video_stream(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/audio_only.mp4"},
            )
            self.assertEqual(r.status_code, 422)

    def test_07_invalid_relative_paths_and_traversal(self) -> None:
        bad_paths = [
            "../secret.mp4",
            "uploads/../../etc/passwd",
            "/etc/passwd",
            "C:/Windows/win.ini",
            "uploads\\valid_sample.mp4",
            ".",
        ]
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            for bad in bad_paths:
                r = self.client.post(
                    "/videos/inspect",
                    headers=self._headers(),
                    json={"file_path": bad},
                )
                self.assertEqual(r.status_code, 400, f"Path should fail: {bad}")

    def test_08_missing_file(self) -> None:
        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/nonexistent.mp4"},
            )
            self.assertEqual(r.status_code, 404)

    def test_09_ffprobe_timeout(self) -> None:
        mock_proc = MagicMock()
        mock_proc.kill = MagicMock()
        mock_proc.communicate = AsyncMock(return_value=(b"", b""))

        with (
            patch("app.utils.internal_auth.get_settings", return_value=self.settings),
            patch("app.routers.videos.get_settings", return_value=self.settings),
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=mock_proc)),
            patch("asyncio.wait_for", side_effect=asyncio.TimeoutError),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/valid_sample.mp4"},
            )
            self.assertEqual(r.status_code, 504)
            mock_proc.kill.assert_called_once()

    def test_10_missing_ffprobe_executable(self) -> None:
        missing_ffprobe_settings = Settings(
            api_secret=self.secret,
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
            ffprobe_path="nonexistent_ffprobe_executable_xyz",
        )
        with (
            patch("app.utils.internal_auth.get_settings", return_value=missing_ffprobe_settings),
            patch("app.routers.videos.get_settings", return_value=missing_ffprobe_settings),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/valid_sample.mp4"},
            )
            self.assertEqual(r.status_code, 503)

    def test_11_oversized_file(self) -> None:
        tiny_limit_settings = Settings(
            api_secret=self.secret,
            upload_dir=self.upload_dir,
            jobs_dir=self.jobs_dir,
            output_dir=self.outputs_dir,
            max_upload_size_mb=1,
        )
        fake_stat = MagicMock()
        fake_stat.st_size = 2 * 1024 * 1024
        fake_stat.st_mode = self.valid_mp4.stat().st_mode

        with (
            patch("app.utils.internal_auth.get_settings", return_value=tiny_limit_settings),
            patch("app.routers.videos.get_settings", return_value=tiny_limit_settings),
            patch("pathlib.Path.stat", return_value=fake_stat),
        ):
            r = self.client.post(
                "/videos/inspect",
                headers=self._headers(),
                json={"file_path": "uploads/valid_sample.mp4"},
            )
            self.assertEqual(r.status_code, 413)


if __name__ == "__main__":
    unittest.main()
