import math
import threading
import time
import unittest
from unittest.mock import patch

from clipforge.optional_media import BoundedFrameCache
from clipforge.captions import resolve_caption_font, write_ass
from clipforge.engine import SpeechSegment, WordTiming, clamp_transcript_timestamps
from clipforge.transcript import retime_word


class ReliabilityHardeningTests(unittest.TestCase):
    def test_frame_cache_is_byte_and_item_bounded_lru(self):
        cache = BoundedFrameCache(max_bytes=7, max_items=2)
        cache.put("a", b"1234"); cache.put("b", b"12")
        self.assertEqual(cache.get("a"), b"1234")
        cache.put("c", b"1234")
        self.assertIsNone(cache.get("b"))
        self.assertLessEqual(cache.bytes_used, 7)
        self.assertLessEqual(len(cache), 2)

    def test_font_fallback_is_deterministic(self):
        with patch("platform.system", return_value="Other"):
            with patch("clipforge.captions.shutil.which", return_value=None):
                self.assertEqual(resolve_caption_font("Definitely Missing"), "Arial")
                self.assertEqual(resolve_caption_font(), "Arial")

    def test_unicode_caption_escaping_keeps_devanagari_and_accents(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "unicode.ass"
            write_ass([SpeechSegment(0, 2, "नमस्ते español {test}")], 0, 2, target)
            text = target.read_text(encoding="utf-8-sig")
            self.assertIn("नमस्ते español", text)
            self.assertIn(r"\{test\}", text)

    def test_ninety_minute_transcript_is_clamped_monotonically(self):
        duration = 90 * 60
        raw = [
            SpeechSegment(120.0, 121.0, "first", [WordTiming(120.2, 120.7, "first")]),
            SpeechSegment(119.0, 123.0, "out of order", [WordTiming(118.0, 122.0, "second")]),
            SpeechSegment(float("nan"), 130.0, "invalid", []),
            SpeechSegment(duration - 2, duration + 30, "last", [WordTiming(duration - 1, duration + 20, "last")]),
        ]
        fixed = clamp_transcript_timestamps(raw, duration)
        self.assertEqual(len(fixed), 3)
        for item in fixed:
            self.assertGreater(item.end, item.start)
            self.assertLessEqual(item.end, duration)
        self.assertLessEqual(fixed[0].end, fixed[1].start)
        for item in fixed:
            previous = item.start
            for word in item.words:
                self.assertGreaterEqual(word.start, previous)
                self.assertGreater(word.end, word.start)
                self.assertLessEqual(word.end, item.end)
                previous = word.end

    def test_retime_rejects_nonfinite_word_timestamps(self):
        cue = SpeechSegment(0, 2, "hello world", [WordTiming(0, .8, "hello"), WordTiming(1, 1.8, "world")])
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError): retime_word(cue, 0, value, .5)


if __name__ == "__main__": unittest.main()
