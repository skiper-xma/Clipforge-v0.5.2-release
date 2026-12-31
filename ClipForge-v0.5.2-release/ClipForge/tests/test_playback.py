import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from clipforge.playback import FFmpegFrameReader


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class PlaybackReaderTests(unittest.TestCase):
    def test_reader_buffers_frames_and_closes_without_orphan(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "short.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=size=160x120:rate=12", "-t", "1", "-pix_fmt", "yuv420p", str(video)], check=True)
            reader = FFmpegFrameReader(str(video), fps=12, width=160, height=120, buffer_size=2)
            reader.start_reader()
            frame = None
            deadline = time.monotonic() + 5
            while frame is None and time.monotonic() < deadline:
                frame = reader.get_frame(0.1)
            self.assertIsNotNone(frame)
            self.assertEqual(len(frame), 160 * 120 * 3)
            reader.close()
            self.assertFalse(reader._thread.is_alive())
            self.assertIsNone(reader._process)

    def test_seek_restarts_reader_and_close_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "short.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=size=160x120:rate=12", "-t", "1", "-pix_fmt", "yuv420p", str(video)], check=True)
            reader = FFmpegFrameReader(str(video), fps=12, width=160, height=120)
            reader.start_reader(); reader.seek(.4)
            self.assertIsNotNone(reader.get_frame(5))
            reader.close(); reader.close()
            self.assertFalse(reader._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
