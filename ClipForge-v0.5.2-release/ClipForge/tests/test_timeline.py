import unittest

from clipforge.timeline import Timeline, TimelineClip, TimelineHistory, TimelineTrack


class TimelineModelTests(unittest.TestCase):
    def setUp(self):
        self.timeline = Timeline(frame_rate=30)
        self.video = TimelineTrack("v1", "video", "Video 1")
        self.timeline.add_track(self.video)

    def clip(self, clip_id="c1", start=0.0, source_in=0.0, source_out=5.0):
        return TimelineClip(clip_id, "source.mp4", source_in, source_out, start, "v1", "video")

    def test_duration_uses_latest_timeline_end(self):
        self.video.add(self.clip())
        self.video.add(self.clip("c2", 8, 2, 7))
        self.assertEqual(self.timeline.duration, 13)

    def test_frame_snapping(self):
        self.assertAlmostEqual(self.timeline.snap(1.02), 31 / 30)

    def test_exact_rational_frame_rate_snapping(self):
        ntsc = Timeline(frame_rate=30000 / 1001, frame_rate_num=30000, frame_rate_den=1001)
        self.assertAlmostEqual(ntsc.snap(1.0), 30 * 1001 / 30000)

    def test_decimal_frame_rate_is_not_rounded_to_integer(self):
        timeline = Timeline(frame_rate=29.97)
        self.assertEqual((timeline.frame_rate_num, timeline.frame_rate_den), (2997, 100))

    def test_rejects_non_finite_clip_time(self):
        with self.assertRaises(ValueError):
            self.video.add(self.clip(start=float("nan")))

    def test_rejects_wrong_track_kind(self):
        audio = TimelineTrack("a1", "audio", "Audio 1")
        with self.assertRaises(ValueError):
            audio.add(self.clip())

    def test_overlap_can_be_disallowed(self):
        self.video.add(self.clip())
        with self.assertRaises(ValueError):
            self.video.add(self.clip("c2", 4), allow_overlap=False)

    def test_locked_track_rejects_changes(self):
        self.video.locked = True
        with self.assertRaises(ValueError):
            self.video.add(self.clip())

    def test_remove_returns_clip(self):
        original = self.clip()
        self.video.add(original)
        self.assertEqual(self.video.remove("c1"), original)
        self.assertEqual(self.video.clips, [])

    def test_duplicate_track_ids_rejected(self):
        with self.assertRaises(ValueError):
            self.timeline.add_track(TimelineTrack("v1", "video", "Duplicate"))


class TimelineHistoryTests(unittest.TestCase):
    def setUp(self):
        self.timeline = Timeline()
        self.track = TimelineTrack("v1", "video", "Video")
        self.timeline.add_track(self.track)
        self.track.add(TimelineClip("c1", "a.mp4", 0, 10, 0, "v1"))
        self.history = TimelineHistory(self.timeline, limit=2)

    def test_undo_and_redo_move(self):
        self.history.move("v1", "c1", 5)
        self.assertEqual(self.timeline.tracks[0].get("c1").timeline_start, 5)
        self.assertTrue(self.history.undo())
        self.assertEqual(self.timeline.tracks[0].get("c1").timeline_start, 0)
        self.assertTrue(self.history.redo())
        self.assertEqual(self.timeline.tracks[0].get("c1").timeline_start, 5)

    def test_new_edit_clears_redo_stack(self):
        self.history.move("v1", "c1", 5)
        self.history.undo()
        self.history.move("v1", "c1", 8)
        self.assertFalse(self.history.can_redo)

    def test_failed_edit_is_not_recorded(self):
        with self.assertRaises(ValueError):
            self.history.move("v1", "c1", -1)
        self.assertFalse(self.history.can_undo)
        self.assertEqual(self.timeline.tracks[0].get("c1").timeline_start, 0)

    def test_history_limit_discards_oldest_state(self):
        for position in (1, 2, 3):
            self.history.move("v1", "c1", position)
        self.history.undo()
        self.history.undo()
        self.assertEqual(self.timeline.tracks[0].get("c1").timeline_start, 1)
        self.assertFalse(self.history.can_undo)


class TimelineEditingTests(unittest.TestCase):
    def setUp(self):
        self.track = TimelineTrack("v1", "video", "Video")
        self.original = TimelineClip("clip1", "source.mp4", 2.0, 12.0, 5.0, "v1")
        self.track.add(self.original)

    def test_move_preserves_source_range(self):
        old = self.track.move("clip1", 20.0)
        moved = self.track.get("clip1")
        self.assertEqual(old.timeline_start, 5.0)
        self.assertEqual(moved.timeline_start, 20.0)
        self.assertEqual((moved.source_in, moved.source_out), (2.0, 12.0))

    def test_trim_updates_duration(self):
        self.track.trim("clip1", source_in=4.0, source_out=9.0)
        clip = self.track.get("clip1")
        self.assertEqual(clip.duration, 5.0)
        self.assertEqual(clip.timeline_end, 10.0)

    def test_split_preserves_source_alignment(self):
        left, right = self.track.split("clip1", 9.0)
        self.assertEqual((left.source_in, left.source_out), (2.0, 6.0))
        self.assertEqual((right.source_in, right.source_out), (6.0, 12.0))
        self.assertEqual((left.timeline_start, right.timeline_start), (5.0, 9.0))
        self.assertEqual(sum(c.duration for c in self.track.clips), 10.0)

    def test_split_rejects_clip_boundaries(self):
        with self.assertRaises(ValueError):
            self.track.split("clip1", 5.0)

    def test_locked_track_rejects_move(self):
        self.track.locked = True
        with self.assertRaises(ValueError):
            self.track.move("clip1", 20.0)


if __name__ == "__main__":
    unittest.main()

class TimelineTrackGainTests(unittest.TestCase):
    def test_track_gain_is_bounded(self):
        timeline = Timeline()
        with self.assertRaises(ValueError):
            timeline.add_track(TimelineTrack('audio', 'audio', 'Audio', gain=2.5))

    def test_track_gain_accepts_safe_range(self):
        timeline = Timeline()
        timeline.add_track(TimelineTrack('audio', 'audio', 'Audio', gain=0.75))
        self.assertEqual(timeline.tracks[0].gain, 0.75)
