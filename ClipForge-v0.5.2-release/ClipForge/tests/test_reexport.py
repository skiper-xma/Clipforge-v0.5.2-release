import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from clipforge.reexport import reexport_single_clip
from clipforge.engine import SpeechSegment


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class SingleClipReexportTests(unittest.TestCase):
    def test_edited_caption_sidecar_renders_single_clip_without_transcription(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            output = Path(tmp) / "edited.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=c=blue:s=320x240:r=10", "-t", "1", "-pix_fmt", "yuv420p", str(source)], check=True)
            result = reexport_single_clip(source, 0, 1, output, "Updated caption text",
                                          width=320, height=568, encoder="libx264")
            self.assertTrue(result.is_file())
            self.assertIn("Updated caption text", output.with_suffix(".srt").read_text(encoding="utf-8"))

    def test_reexport_preserves_multiple_individual_srt_cues(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            output = Path(tmp) / "multi-cue.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=c=blue:s=320x240:r=10", "-t", "2", "-pix_fmt", "yuv420p", str(source)], check=True)
            cues = [SpeechSegment(0.2, 0.65, "First timed cue"), SpeechSegment(1.1, 1.8, "Second timed cue")]
            reexport_single_clip(source, 0, 2, output, "unused", width=320, height=568,
                                 encoder="libx264", caption_cues=cues)
            srt = output.with_suffix(".srt").read_text(encoding="utf-8")
            self.assertIn("00:00:00,200 --> 00:00:00,650", srt)
            self.assertIn("00:00:01,100 --> 00:00:01,800", srt)


    def test_caption_cues_burn_even_when_caption_text_is_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            output = Path(tmp) / "blank-caption.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "color=c=blue:s=320x240:r=10", "-t", "1", "-pix_fmt", "yuv420p", str(source)], check=True)
            cues = [SpeechSegment(.1, .8, "Cue text still burns")]
            reexport_single_clip(source, 0, 1, output, "", caption_cues=cues,
                                 width=320, height=568, encoder="libx264")
            self.assertTrue(output.is_file())
            self.assertIn("Cue text still burns", output.with_suffix(".srt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
