import tempfile
import unittest
from pathlib import Path

from clipforge.engine import SpeechSegment, WordTiming
from clipforge.transcript import (edit_word, format_timestamp, parse_srt,
                                  retime_word, write_srt_cues)


class TranscriptEditingTests(unittest.TestCase):
    def test_parse_and_write_preserves_individual_cue_timings(self):
        source = """1\n00:00:00,250 --> 00:00:01,100\nFirst cue\n\n2\n00:00:01,450 --> 00:00:02,000\nSecond cue\n"""
        cues = parse_srt(source, offset=5.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_srt_cues(cues, 5.0, 7.0, Path(tmp) / "captions.srt")
            text = path.read_text(encoding="utf-8")
        self.assertIn("00:00:00,250 --> 00:00:01,100", text)
        self.assertIn("00:00:01,450 --> 00:00:02,000", text)
        self.assertEqual(len(parse_srt(text)), 2)

    def test_edit_word_retains_timing(self):
        cue = SpeechSegment(0, 2, "hello world", [WordTiming(0, .7, "hello"), WordTiming(.8, 1.5, "world")])
        changed = edit_word(cue, 1, "there")
        self.assertEqual(changed.text, "hello there")
        self.assertEqual((changed.words[1].start, changed.words[1].end), (.8, 1.5))

    def test_retime_word_is_clamped_by_neighbouring_words(self):
        cue = SpeechSegment(0, 2, "hello world", [WordTiming(0, .7, "hello"), WordTiming(.8, 1.5, "world")])
        changed = retime_word(cue, 1, .9, 1.7)
        self.assertEqual((changed.words[1].start, changed.words[1].end), (.9, 1.7))
        with self.assertRaises(ValueError):
            retime_word(cue, 1, .5, 1.0)


    def test_retime_word_rejects_non_finite_values(self):
        from clipforge.transcript import retime_word
        from clipforge.engine import SpeechSegment, WordTiming
        cue = SpeechSegment(0, 2, 'hello world', [WordTiming(0, 1, 'hello'), WordTiming(1, 2, 'world')])
        for start, end in ((float('nan'), 0.5), (0.2, float('inf')), (float('-inf'), 0.5)):
            with self.assertRaises(ValueError):
                retime_word(cue, 0, start, end)

    def test_parse_srt_rejects_invalid_minute_field(self):
        from clipforge.transcript import parse_srt
        with self.assertRaises(ValueError):
            parse_srt('1\\n00:99:00,000 --> 00:99:01,000\\nBad timestamp')


if __name__ == "__main__":
    unittest.main()
