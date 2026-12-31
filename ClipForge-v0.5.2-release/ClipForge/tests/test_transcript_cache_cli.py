import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipforge.engine import SpeechSegment, save_transcript


class TranscriptCacheCliTests(unittest.TestCase):
    def test_cli_reuses_matching_transcript_without_loading_whisper(self):
        from clipforge.engine import main
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "source.mp4"
            video.write_bytes(b"video fixture")
            output = root / "output"
            output.mkdir()
            save_transcript([SpeechSegment(0, 2, "This is a complete useful sentence!")],
                            output / "transcript.json", source=video)
            argv = ["clipforge.engine", str(video), "--output", str(output),
                    "--min-seconds", "1", "--max-seconds", "3", "--clips", "1",
                    "--reuse-cached-transcript"]
            with patch.object(sys, "argv", argv), \
                 patch("clipforge.engine.require_ffmpeg", return_value="ffmpeg"), \
                 patch("clipforge.engine.transcribe", side_effect=AssertionError("Whisper should not run")), \
                 patch("clipforge.engine.run_ffmpeg") as render:
                self.assertEqual(main(), 0)
            render.assert_called_once()
            self.assertTrue((output / "clip_01.srt").is_file())
            self.assertTrue((output / "clip_report.csv").is_file())


if __name__ == "__main__":
    unittest.main()
