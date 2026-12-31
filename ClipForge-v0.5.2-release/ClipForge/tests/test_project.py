import tempfile
import unittest
from pathlib import Path

from clipforge.project import ClipForgeProject, PROJECT_FORMAT, PROJECT_VERSION
from clipforge.timeline import Timeline, TimelineClip, TimelineTrack


class ProjectPersistenceTests(unittest.TestCase):
    def make_project(self):
        timeline = Timeline(frame_rate=29.97)
        video = TimelineTrack("v1", "video", "Main video")
        video.add(TimelineClip("c1", "media/source.mp4", 1.25, 8.5, 0.0, "v1", "video", "Opening"))
        video.locked = True
        timeline.add_track(video)
        return ClipForgeProject(
            title="Demo edit", timeline=timeline,
            media_paths=["media/source.mp4"], export_settings={"ratio": "9:16", "quality": 1080},
        )

    def test_dict_round_trip_preserves_timeline_and_settings(self):
        project = self.make_project()
        restored = ClipForgeProject.from_dict(project.to_dict())
        self.assertEqual(restored.title, project.title)
        self.assertEqual(restored.timeline.frame_rate, 29.97)
        self.assertEqual(restored.timeline.tracks[0].clips[0], project.timeline.tracks[0].clips[0])
        self.assertTrue(restored.timeline.tracks[0].locked)
        self.assertEqual(restored.export_settings, project.export_settings)

    def test_save_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "edit.clipforge"
            saved = self.make_project().save(path)
            loaded = ClipForgeProject.load(saved)
            self.assertEqual(loaded.title, "Demo edit")
            self.assertEqual(loaded.timeline.duration, 7.25)

    def test_rejects_wrong_format_and_future_version(self):
        with self.assertRaises(ValueError):
            ClipForgeProject.from_dict({"format": "other", "version": 1})
        with self.assertRaises(ValueError):
            ClipForgeProject.from_dict({"format": PROJECT_FORMAT, "version": PROJECT_VERSION + 1})

    def test_rejects_duplicate_clip_ids_across_tracks(self):
        project = self.make_project()
        audio = TimelineTrack("a1", "audio", "Audio")
        audio.add(TimelineClip("c1", "audio.wav", 0, 1, 0, "a1", "audio"))
        project.timeline.add_track(audio)
        with self.assertRaises(ValueError):
            project.to_dict()

    def test_rejects_non_json_export_settings(self):
        project = self.make_project()
        project.export_settings = {"bad": object()}
        with self.assertRaises(ValueError):
            project.to_dict()

    def test_rejects_malformed_track_object_cleanly(self):
        project = self.make_project()
        project.timeline.tracks[0].id = 42
        with self.assertRaises(ValueError):
            project.to_dict()

    def test_rejects_mutated_invalid_frame_rate(self):
        project = self.make_project()
        project.timeline.frame_rate = float("inf")
        with self.assertRaises(ValueError):
            project.to_dict()

    def test_rejects_nan_in_project_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.clipforge"
            path.write_text('{"format":"clipforge-project","version":1,"timeline":{"frame_rate":NaN}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                ClipForgeProject.load(path)


    def test_rational_frame_rate_round_trip(self):
        project = ClipForgeProject(timeline=Timeline(frame_rate=30000 / 1001, frame_rate_num=30000, frame_rate_den=1001))
        restored = ClipForgeProject.from_dict(project.to_dict())
        self.assertEqual((restored.timeline.frame_rate_num, restored.timeline.frame_rate_den), (30000, 1001))

    def test_rejects_frame_rate_ratio_mismatch(self):
        project = ClipForgeProject()
        project.timeline.frame_rate = 25.0
        with self.assertRaisesRegex(ValueError, "does not match"):
            project.to_dict()

    def test_from_dict_rejects_legacy_float_rational_mismatch_before_timeline_construction(self):
        payload = {"format": PROJECT_FORMAT, "version": PROJECT_VERSION,
                   "timeline": {"frame_rate": 30.0, "frame_rate_num": 24, "frame_rate_den": 1, "tracks": []}}
        with self.assertRaisesRegex(ValueError, "does not match"):
            ClipForgeProject.from_dict(payload)

if __name__ == "__main__":
    unittest.main()


class FrameRateTypeTests(unittest.TestCase):
    def test_non_numeric_and_boolean_frame_rates_raise_value_error(self):
        for value in ("30", True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    Timeline(frame_rate=value)

    def test_project_from_dict_wraps_invalid_frame_rate_as_value_error(self):
        for value in ("30", True):
            payload = {"format": PROJECT_FORMAT, "version": PROJECT_VERSION,
                       "timeline": {"frame_rate": value, "tracks": []}}
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    ClipForgeProject.from_dict(payload)
