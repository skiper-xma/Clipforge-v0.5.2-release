import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from clipforge.scenes import detect_scene_changes


class SceneDetectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.video = Path(self.temp.name) / "sample.mp4"
        self.video.write_bytes(b"fixture")

    def tearDown(self):
        self.temp.cleanup()

    @patch("clipforge.scenes.shutil.which", return_value="ffmpeg")
    @patch("clipforge.scenes.subprocess.run")
    def test_parses_and_deduplicates_scene_timestamps(self, run, _which):
        run.return_value = SimpleNamespace(returncode=0, stdout="", stderr="pts_time:1.25\\npts_time:1.40\\npts_time:2.00\\n")
        result = detect_scene_changes(self.video, min_interval=0.5)
        self.assertEqual(result, [1.25, 2.0])

    def test_rejects_invalid_threshold(self):
        with self.assertRaises(ValueError):
            detect_scene_changes(self.video, threshold=0)

    def test_rejects_missing_media(self):
        with self.assertRaises(FileNotFoundError):
            detect_scene_changes(self.video.with_name("missing.mp4"))

    @patch("clipforge.scenes.shutil.which", return_value="ffmpeg")
    @patch("clipforge.scenes.subprocess.run")
    def test_reports_ffmpeg_failure(self, run, _which):
        run.return_value = SimpleNamespace(returncode=1, stdout="", stderr="decode failed")
        with self.assertRaisesRegex(RuntimeError, "Scene detection failed"):
            detect_scene_changes(self.video)

    @patch("clipforge.scenes.shutil.which", return_value="ffmpeg")
    @patch("clipforge.scenes.subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 2))
    def test_timeout_is_reported_with_duration_and_filename(self, _run, _which):
        with self.assertRaisesRegex(RuntimeError, r"timed out after 2s.*sample.mp4"):
            detect_scene_changes(self.video, timeout=2)


if __name__ == "__main__":
    unittest.main()
