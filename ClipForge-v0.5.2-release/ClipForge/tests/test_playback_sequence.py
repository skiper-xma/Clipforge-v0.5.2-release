import unittest
from clipforge.timeline import TimelineClip
from clipforge.playback import PlaybackSequence


class PlaybackSequenceTests(unittest.TestCase):
    def setUp(self):
        self.first = TimelineClip("v1", "one.mp4", 0, 3, 0, "video-1", "video", "one")
        self.second = TimelineClip("v2", "two.mp4", 2, 5, 3, "video-1", "video", "two")
        self.audio = TimelineClip("a1", "music.wav", 0, 8, 0, "audio-1", "audio", "music")
        self.sequence = PlaybackSequence([self.second, self.audio, self.first])

    def test_clips_are_ordered_and_following_is_contiguous(self):
        self.assertEqual(self.sequence.at(1).id, "v1")
        self.assertEqual(self.sequence.following(self.first).id, "v2")
        self.assertEqual(self.sequence.next_after(3).id, "v2")

    def test_gaps_resolve_to_next_clip_without_audio_track_interference(self):
        gap_sequence = PlaybackSequence([self.first, self.audio,
            TimelineClip("v3", "three.mp4", 0, 2, 5, "video-1", "video", "three")])
        self.assertIsNone(gap_sequence.at(4))
        self.assertEqual(gap_sequence.next_after(4).id, "v3")


if __name__ == "__main__":
    unittest.main()
