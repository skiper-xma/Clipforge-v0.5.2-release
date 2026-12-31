import unittest
import subprocess
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from clipforge.media import VideoInfo, probe_video
from clipforge.processes import process_group_options, terminate_process_tree


class MediaInfoTests(unittest.TestCase):
    def test_video_info_formats_duration_and_dimensions(self):
        info = VideoInfo(125.8, 1920, 1080, 10 * 1024 * 1024)
        self.assertEqual(info.display, "10.0 MB  ·  1920 × 1080  ·  2:05")

    def test_video_info_exposes_exact_rational_frame_rate(self):
        payload = '{"format":{"duration":"10"},"streams":[{"codec_type":"video","width":1920,"height":1080,"avg_frame_rate":"30000/1001"}]}'
        with patch("clipforge.media.shutil.which", return_value="ffprobe"):
            with patch("clipforge.media.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=payload)):
                with patch.object(Path, "stat") as stat:
                    stat.return_value.st_size = 123
                    info = probe_video(Path("sample.mp4"))
        self.assertEqual((info.frame_rate_num, info.frame_rate_den), (30000, 1001))
        self.assertAlmostEqual(info.frame_rate, 30000 / 1001)

    def test_invalid_frame_rate_does_not_discard_video_metadata(self):
        payload = '{"format":{"duration":"10"},"streams":[{"codec_type":"video","width":1280,"height":720,"avg_frame_rate":"N/A"}]}'
        with patch("clipforge.media.shutil.which", return_value="ffprobe"):
            with patch("clipforge.media.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=payload)):
                with patch.object(Path, "stat") as stat:
                    stat.return_value.st_size = 123
                    info = probe_video(Path("sample.mp4"))
        self.assertEqual((info.width, info.height, info.duration_seconds), (1280, 720, 10.0))
        self.assertIsNone(info.frame_rate)

    def test_missing_ffprobe_returns_file_size_only(self):
        with patch("clipforge.media.shutil.which", return_value=None):
            with patch.object(Path, "stat") as stat:
                stat.return_value.st_size = 1234
                info = probe_video(Path("sample.mp4"))
        self.assertIsNone(info.duration_seconds)
        self.assertEqual(info.size_bytes, 1234)


class ProcessIsolationTests(unittest.TestCase):
    def test_process_isolation_option_is_platform_specific(self):
        options = process_group_options()
        if __import__("os").name == "nt":
            self.assertIn("creationflags", options)
        else:
            self.assertEqual(options, {"start_new_session": True})


if __name__ == "__main__":
    unittest.main()


class MediaProbeRobustnessTests(unittest.TestCase):
    def _probe_payload(self, rotation_field):
        stream = {"codec_type": "video", "width": 1920, "height": 1080,
                  "avg_frame_rate": "30/1"}
        stream.update(rotation_field)
        return __import__("json").dumps({"format": {"duration": "5"}, "streams": [stream]})

    def test_rotation_side_data_swaps_dimensions_for_90_and_270_degrees(self):
        for rotation in (90, -90, 270, -270):
            payload = self._probe_payload({"side_data_list": [{"rotation": rotation}]})
            with self.subTest(rotation=rotation), patch("clipforge.media.shutil.which", return_value="ffprobe"), \
                 patch("clipforge.media.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=payload)), \
                 patch.object(Path, "stat") as stat:
                stat.return_value.st_size = 100
                info = probe_video(Path("phone.mp4"))
                self.assertEqual((info.width, info.height), (1080, 1920))

    def test_rotation_tag_swaps_dimensions(self):
        payload = self._probe_payload({"tags": {"rotate": "90"}})
        with patch("clipforge.media.shutil.which", return_value="ffprobe"), \
             patch("clipforge.media.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=payload)), \
             patch.object(Path, "stat") as stat:
            stat.return_value.st_size = 100
            info = probe_video(Path("phone.mp4"))
        self.assertEqual((info.width, info.height), (1080, 1920))

    def test_timeout_and_oserror_return_size_only_metadata(self):
        for error in (subprocess.TimeoutExpired("ffprobe", 1), OSError("missing binary")):
            with self.subTest(error=type(error).__name__), patch("clipforge.media.shutil.which", return_value="ffprobe"), \
                 patch("clipforge.media.subprocess.run", side_effect=error), patch.object(Path, "stat") as stat:
                stat.return_value.st_size = 321
                info = probe_video(Path("broken.mp4"))
                self.assertEqual(info.size_bytes, 321)
                self.assertIsNone(info.width)


class WindowsTerminationSafetyTests(unittest.TestCase):
    def test_taskkill_timeout_falls_back_to_process_terminate(self):
        fake_process = SimpleNamespace(poll=lambda: None, pid=1234, terminate=lambda: setattr(fake_process, "terminated", True))
        fake_process.terminated = False
        for failure in (subprocess.TimeoutExpired("taskkill", 1), OSError("taskkill unavailable")):
            fake_process.terminated = False
            with self.subTest(failure=type(failure).__name__), \
                 patch("clipforge.processes.os.name", "nt"), \
                 patch("clipforge.processes.subprocess.run", side_effect=failure):
                terminate_process_tree(fake_process, timeout=0.1)
            self.assertTrue(fake_process.terminated)
