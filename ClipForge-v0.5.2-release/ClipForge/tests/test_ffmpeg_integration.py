import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from clipforge.engine import Candidate, SpeechSegment, WordTiming, run_ffmpeg
from clipforge.captions import write_ass


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe are required")
class FFmpegIntegrationTests(unittest.TestCase):
    def test_yuv444_input_exports_mobile_compatible_yuv420p_and_special_subtitle_path(self):
        with tempfile.TemporaryDirectory(prefix="cf_export_") as folder:
            root = Path(folder)
            source = root / "source.mp4"
            subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                            "-f", "lavfi", "-i", "testsrc=size=128x96:rate=25",
                            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                            "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv444p",
                            "-c:a", "aac", str(source)], check=True, capture_output=True)
            special_dir = root / "sub [test], dir"
            special_dir.mkdir()
            subtitle = special_dir / "cap's [one], two.srt"
            subtitle.write_text("1\n00:00:00,000 --> 00:00:01,500\nHello captions\n", encoding="utf-8")
            output = root / "result.mp4"
            run_ffmpeg(shutil.which("ffmpeg"), source, Candidate(0, 1.8, 1, "test"),
                       output, 128, 128, subtitle)
            probe = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-select_streams", "v:0",
                                    "-show_entries", "stream=pix_fmt,width,height", "-of", "json", str(output)],
                                   check=True, capture_output=True, text=True)
            stream = json.loads(probe.stdout)["streams"][0]
            self.assertEqual(stream["pix_fmt"], "yuv420p")
            self.assertEqual((stream["width"], stream["height"]), (128, 128))

    def test_ass_blur_fill_and_loudnorm_export_smoke(self):
        with tempfile.TemporaryDirectory(prefix="cf_ass_blur_") as folder:
            root = Path(folder)
            source = root / "landscape.mp4"
            subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                            "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25",
                            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                            "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv444p",
                            "-c:a", "aac", str(source)], check=True, capture_output=True)
            ass = root / "captions.ass"
            write_ass([SpeechSegment(0, 1.8, "Hello world", [WordTiming(0, .8, "Hello"), WordTiming(.8, 1.8, "world")])],
                      0, 1.8, ass, preset="Minimal Box", width=180, height=320)
            output = root / "vertical_blur.mp4"
            run_ffmpeg(shutil.which("ffmpeg"), source, Candidate(0, 1.8, 1, "test"), output,
                       180, 320, ass, framing="blur-fill", normalize_audio=True, encoder="libx264")
            probe = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries",
                                    "stream=width,height,pix_fmt", "-of", "json", str(output)],
                                   check=True, capture_output=True, text=True)
            stream = json.loads(probe.stdout)["streams"][0]
            self.assertEqual((stream["width"], stream["height"]), (180, 320))
            self.assertEqual(stream["pix_fmt"], "yuv420p")


if __name__ == "__main__":
    unittest.main()
