import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipforge.engine import Candidate, SpeechSegment, main


class CliAspectRatioTests(unittest.TestCase):
    def _run(self, ratio, extra=()):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "source.mp4"
            video.touch()
            output = Path(folder) / "output"
            args = ["clipforge", str(video), "--aspect-ratio", ratio, "--output", str(output), *extra]
            captured = []
            with patch.object(sys, "argv", args), \
                 patch("clipforge.engine.require_ffmpeg", return_value="ffmpeg"), \
                 patch("clipforge.engine.transcribe", return_value=[SpeechSegment(0, 30, "A useful sentence with enough words.")]), \
                 patch("clipforge.engine.make_candidates", return_value=[Candidate(0, 25, 5, "sample")]), \
                 patch("clipforge.engine.write_srt"), \
                 patch("clipforge.engine.run_ffmpeg", side_effect=lambda _f, _v, _c, _o, w, h, _s=None: captured.append((w, h))):
                self.assertEqual(main(), 0)
            return captured[0]

    def test_cli_computes_16_9_1_1_and_4_5_dimensions(self):
        self.assertEqual(self._run("16:9"), (1920, 1080))
        self.assertEqual(self._run("1:1"), (1920, 1920))
        self.assertEqual(self._run("4:5"), (1536, 1920))

    def test_cli_preserves_explicit_dimensions(self):
        self.assertEqual(self._run("16:9", ("--width", "1280", "--height", "720")), (1280, 720))


if __name__ == "__main__":
    unittest.main()
