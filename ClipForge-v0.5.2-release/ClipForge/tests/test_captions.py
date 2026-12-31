import tempfile
import unittest
from pathlib import Path

from clipforge.captions import write_ass, resolve_caption_font
from clipforge.engine import SpeechSegment, WordTiming


class AssCaptionTests(unittest.TestCase):
    def test_ass_has_karaoke_words_style_and_safe_zone_position(self):
        segment = SpeechSegment(0, 2, "Hello world", [WordTiming(0, 0.8, "Hello"), WordTiming(0.8, 2, "world")])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "captions.ass"
            write_ass([segment], 0, 2, path, preset="Bold Pop", width=1080, height=1920)
            content = path.read_text(encoding="utf-8-sig")
            self.assertIn(f"Style: Default,{resolve_caption_font('Arial')},66", content)
            self.assertIn(r"{\k80}Hello", content)
            self.assertIn(r"{\k120}world", content)
            self.assertIn(r"\pos(540,1248)", content)

    def test_minimal_box_uses_rounded_vector_panel(self):
        segment = SpeechSegment(0, 1, "Box caption")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "box.ass"
            write_ass([segment], 0, 1, path, preset="Minimal Box")
            content = path.read_text(encoding="utf-8-sig")
            self.assertIn("Dialogue: 0", content)
            self.assertIn("\\1c&H000000&\\1a&H99&", content)
            self.assertIn("BorderStyle", content)
            self.assertIn(r"\p1", content)
            self.assertIn("m -334 -55", content)

    def test_bold_pop_uses_distinct_karaoke_colours_and_standard_border(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bold.ass"
            write_ass([SpeechSegment(0, 1, "Hello world", [WordTiming(0, .5, "Hello"), WordTiming(.5, 1, "world")])], 0, 1, path, preset="Bold Pop")
            content = path.read_text(encoding="utf-8-sig")
            self.assertIn(f"Style: Default,{resolve_caption_font('Arial')},66,&H0000FFFF,&H00FFFFFF", content)
            self.assertIn(",1,5,2,2,70,70,", content)

    def test_long_caption_is_chunked_to_six_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.ass"
            words = [WordTiming(i * .4, (i + 1) * .4, f"word{i}") for i in range(14)]
            write_ass([SpeechSegment(0, 5.6, " ".join(w.word for w in words), words)], 0, 5.6, path)
            dialogue = [line for line in path.read_text(encoding="utf-8-sig").splitlines() if line.startswith("Dialogue:")]
            self.assertEqual(len(dialogue), 3)


    def test_overlapping_segment_words_do_not_leak_into_other_cue(self):
        first = SpeechSegment(0, 1, "Hello there", [WordTiming(0.0, 0.5, "Hello"), WordTiming(0.5, 1.0, "there")])
        overlapping = SpeechSegment(0.2, 0.8, "intruder phrase", [WordTiming(0.2, 0.5, "INTRUDER"), WordTiming(0.5, 0.8, "PHRASE")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "isolated.ass"
            write_ass([first, overlapping], 0, 1, path)
            dialogue = [line for line in path.read_text(encoding="utf-8-sig").splitlines()
                        if line.startswith("Dialogue: 1")]
            self.assertTrue(dialogue)
            self.assertIn("Hello", dialogue[0])
            self.assertNotIn("INTRUDER", dialogue[0])
            self.assertNotIn("PHRASE", dialogue[0])

    def test_unknown_preset_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                write_ass([], 0, 1, Path(folder) / "x.ass", preset="nope")


if __name__ == "__main__":
    unittest.main()
