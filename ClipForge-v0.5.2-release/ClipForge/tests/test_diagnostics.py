import unittest
from unittest.mock import patch

from clipforge.diagnostics import CheckResult, _binary_check, collect_readiness


class DiagnosticsTests(unittest.TestCase):
    def test_missing_ffmpeg_is_required(self):
        with patch("clipforge.diagnostics.shutil.which", return_value=None):
            result = _binary_check("ffmpeg")
        self.assertEqual(result.status, "required")

    def test_missing_ffprobe_is_warning(self):
        with patch("clipforge.diagnostics.shutil.which", return_value=None):
            result = _binary_check("ffprobe")
        self.assertEqual(result.status, "warning")

    def test_binary_version_timeout_is_non_fatal(self):
        with patch("clipforge.diagnostics.shutil.which", return_value="/fake/ffmpeg"):
            with patch("clipforge.diagnostics.subprocess.run", side_effect=__import__("subprocess").TimeoutExpired("ffmpeg", 4)):
                result = _binary_check("ffmpeg")
        self.assertEqual(result.status, "warning")
        self.assertIn("timed out", result.detail)

    def test_binary_success_uses_first_version_line(self):
        from types import SimpleNamespace
        with patch("clipforge.diagnostics.shutil.which", return_value="/fake/ffmpeg"):
            with patch("clipforge.diagnostics.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="ffmpeg version 7\nmore", stderr="")):
                result = _binary_check("ffmpeg")
        self.assertEqual(result, CheckResult("ffmpeg", "ready", "ffmpeg version 7"))

    def test_readiness_returns_named_checks(self):
        results = collect_readiness()
        names = {item.name for item in results}
        self.assertTrue({"Python", "Tkinter", "ffmpeg", "ffprobe", "Faster-Whisper", "NVIDIA GPU", "Export location"}.issubset(names))

    def test_readiness_status_values_are_constrained(self):
        self.assertTrue(all(item.status in {"ready", "warning", "required"} for item in collect_readiness()))

    def test_export_location_that_is_a_file_is_not_writable_folder(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            file_path = Path(folder) / "not-a-folder"
            file_path.write_text("x", encoding="utf-8")
            results = collect_readiness(file_path)
        export_check = next(item for item in results if item.name == "Export location")
        self.assertEqual(export_check.status, "warning")


if __name__ == "__main__":
    unittest.main()
