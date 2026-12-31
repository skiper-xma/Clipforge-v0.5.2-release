import subprocess
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from clipforge import optional_media
from clipforge.optional_media import available, extract_png, waveform_peaks


class OptionalMediaTests(unittest.TestCase):
    def test_availability_report_is_complete_and_boolean(self):
        report = available()
        for name in ("av", "PIL", "numpy", "pysubs2", "cv2", "mediapipe", "sentence_transformers", "ollama", "ruff", "mypy", "pytest", "PySide6"):
            self.assertIn(name, report)
            self.assertIsInstance(report[name], bool)

    def test_ffmpeg_preview_fallback_extracts_real_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "sample.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=size=320x240:rate=10", "-t", "1", "-pix_fmt", "yuv420p", str(video)], check=True)
            data = extract_png(video, .3, width=160)
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_waveform_fallback_works_without_numpy(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "tone.wav"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=0.25", str(audio)], check=True)
            with patch.object(optional_media, "np", None):
                peaks = waveform_peaks(audio, bins=12)
            self.assertTrue(peaks)
            self.assertTrue(all(0 <= peak <= 1 for peak in peaks))


    def test_waveform_normalize_scales_quiet_audio_to_full_peak(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "quiet.wav"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=0.3", "-af", "volume=0.03", str(audio)], check=True)
            raw = waveform_peaks(audio, bins=24)
            normalized = waveform_peaks(audio, bins=24, normalize=True)
            self.assertLess(max(raw), 0.1)
            self.assertAlmostEqual(max(normalized), 1.0, places=5)

    def test_waveform_peaks_are_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "tone.wav"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=0.25", str(audio)], check=True)
            peaks = waveform_peaks(audio, bins=20)
            self.assertTrue(peaks)
            self.assertTrue(all(0 <= peak <= 1 for peak in peaks))


if __name__ == "__main__":
    unittest.main()
