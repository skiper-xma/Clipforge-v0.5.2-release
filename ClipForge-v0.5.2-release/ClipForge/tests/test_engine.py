import tempfile
import unittest
from pathlib import Path

from clipforge.engine import SpeechSegment, analyze_candidate, make_candidates, score_text, write_srt


class CandidateTests(unittest.TestCase):

    def test_prompt_relevance_prioritizes_requested_topic(self):
        relevant, features, _ = analyze_candidate("The secret to better video editing is planning every scene carefully.", 22, "video editing")
        irrelevant, _, _ = analyze_candidate("The best way to grow tomatoes is to water them daily.", 22, "video editing")
        self.assertGreater(relevant, irrelevant)
        self.assertGreater(features["prompt_relevance"], 0)

    def test_prompt_prioritizes_matching_candidates_but_keeps_fallbacks(self):
        segs = [SpeechSegment(i * 8, i * 8 + 4, text) for i, text in enumerate([
            "The secret to video editing is choosing the right story.",
            "Growing tomatoes requires sunlight and regular watering.",
            "Video editing becomes easier when you plan your clips first.",
            "A healthy garden needs good soil and enough water.",
        ])]
        result = make_candidates(segs, 3, 5, prompt="video editing")
        self.assertTrue(result)
        self.assertTrue(any("tomatoes" in c.text.lower() for c in result))
        self.assertTrue(any(c.features["prompt_relevance"] > 0 for c in result))
        self.assertTrue(any(c.features["prompt_relevance"] == 0 for c in result))

    def test_candidate_exposes_explainable_feature_scores(self):
        segs = [SpeechSegment(i * 5, i * 5 + 4, "First, here is the important reason this works. The result is much better!") for i in range(5)]
        result = make_candidates(segs, 15, 30)
        self.assertTrue(result)
        self.assertIn("narrative_completeness", result[0].features)
        self.assertIn("transcript_signal", result[0].features)

    def test_empty_transcript(self):
        self.assertEqual(make_candidates([], 10, 30), [])

    def test_oversized_segment_is_not_exported_as_oversized_candidate(self):
        segs = [SpeechSegment(0, 80, "This is a very long segment containing an important secret and a useful lesson.")]
        result = make_candidates(segs, 20, 45)
        self.assertTrue(all(c.end - c.start <= 45 for c in result))
        self.assertEqual(result, [])  # No fabricated partial transcript candidate.

    def test_candidate_duration_is_bounded(self):
        segs = [SpeechSegment(i * 5, i * 5 + 4, "Here is an important lesson. Never make this mistake!") for i in range(12)]
        result = make_candidates(segs, 15, 35)
        self.assertTrue(result)
        for candidate in result:
            self.assertGreaterEqual(candidate.end - candidate.start, 15)
            self.assertLessEqual(candidate.end - candidate.start, 35)

    def test_you_know_not_counted_as_two_fillers(self):
        score, reasons = score_text("You know, this is actually the best solution!", 10)
        self.assertGreater(score, 0)
        self.assertIn("hook language", reasons)

    def test_invalid_lengths_rejected(self):
        with self.assertRaises(ValueError):
            make_candidates([], 40, 20)

    def test_step_spaces_candidate_start_times(self):
        segs = [SpeechSegment(i * 2, i * 2 + 2, f"This is a useful point number {i}!") for i in range(20)]
        result = make_candidates(segs, 6, 14, step=10)
        starts = [candidate.start for candidate in result]
        self.assertTrue(starts)
        self.assertTrue(all(b - a >= 9.999 for a, b in zip(starts, starts[1:])))

    def test_non_finite_step_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite positive"):
            make_candidates([SpeechSegment(0, 5, "hello")], 2, 10, step=float("inf"))

    def test_negative_max_gap_rejected(self):
        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            make_candidates([], 2, 10, max_gap=-1)


class SubtitleTests(unittest.TestCase):
    def test_srt_has_valid_timecodes_and_only_clip_overlap(self):
        segs = [SpeechSegment(0, 10, "A sentence that should appear in captions."),
                SpeechSegment(12, 16, "This part is outside the clip.")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample.srt"
            write_srt(segs, 2, 11, out)
            content = out.read_text(encoding="utf-8")
            self.assertIn("00:00:00,000", content)
            self.assertNotIn("outside the clip", content)
            self.assertIn("A sentence", content)


if __name__ == "__main__":
    unittest.main()

class ExportValidationTests(unittest.TestCase):
    def test_odd_output_dimensions_are_rejected(self):
        from clipforge.engine import Candidate, run_ffmpeg
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "input.mp4"
            video.touch()
            with self.assertRaisesRegex(ValueError, "even"):
                run_ffmpeg("ffmpeg", video, Candidate(0, 5, 1, "test"), Path(tmp) / "out.mp4", 721, 1280)

    def test_non_positive_output_dimensions_are_rejected(self):
        from clipforge.engine import Candidate, run_ffmpeg
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "input.mp4"
            video.touch()
            with self.assertRaisesRegex(ValueError, "positive"):
                run_ffmpeg("ffmpeg", video, Candidate(0, 5, 1, "test"), Path(tmp) / "out.mp4", 0, 1280)

    def test_missing_input_video_rejected_before_ffmpeg(self):
        from clipforge.engine import Candidate, run_ffmpeg
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(FileNotFoundError, "does not exist"):
                run_ffmpeg("ffmpeg", Path(tmp) / "missing.mp4", Candidate(0, 5, 1, "test"), Path(tmp) / "out.mp4", 720, 1280)

class RobustnessTests(unittest.TestCase):
    def test_non_finite_segment_times_are_ignored(self):
        segs = [SpeechSegment(float("nan"), 5, "bad"),
                SpeechSegment(0, float("inf"), "bad"),
                SpeechSegment(0, 5, "valid speech")]
        result = make_candidates(segs, 2, 10)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].text, "valid speech")

    def test_overlapping_candidates_are_deduplicated(self):
        segs = [SpeechSegment(i * 1.0, i * 1.0 + 3.0,
                              f"This is the best important lesson number {i}!")
                for i in range(15)]
        result = make_candidates(segs, 8, 12, step=1)
        for left, right in zip(result, result[1:]):
            intersection = max(0.0, min(left.end, right.end) - max(left.start, right.start))
            union = max(left.end, right.end) - min(left.start, right.start)
            self.assertLess(intersection / union, 0.65)

    def test_empty_subtitle_range_writes_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "empty.srt"
            write_srt([SpeechSegment(20, 25, "outside")], 0, 10, out)
            self.assertEqual(out.read_text(encoding="utf-8"), "")


class WordCaptionTests(unittest.TestCase):
    def test_word_timestamps_drive_caption_timecodes(self):
        from clipforge.engine import WordTiming
        seg = SpeechSegment(0, 4, "Hello there. Welcome back!", [
            WordTiming(0.2, 0.7, "Hello"), WordTiming(0.72, 1.0, "there."),
            WordTiming(2.0, 2.5, "Welcome"), WordTiming(2.55, 3.0, "back!"),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "timed.srt"
            write_srt([seg], 0, 4, out)
            content = out.read_text(encoding="utf-8")
            self.assertIn("00:00:00,200 --> 00:00:01,000", content)
            self.assertIn("00:00:02,000 --> 00:00:03,000", content)

    def test_word_captions_are_clipped_to_clip_boundaries(self):
        from clipforge.engine import WordTiming
        seg = SpeechSegment(0, 5, "before inside after", [
            WordTiming(0.1, 0.5, "before"), WordTiming(1.5, 2.0, "inside"),
            WordTiming(4.5, 4.9, "after"),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "range.srt"
            write_srt([seg], 1, 3, out)
            content = out.read_text(encoding="utf-8")
            self.assertIn("inside", content)
            self.assertNotIn("before", content)
            self.assertNotIn("after", content)

class HybridComputeTests(unittest.TestCase):
    def test_hybrid_falls_back_to_cpu_when_cuda_initialization_fails(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from clipforge import engine
        calls = []
        class FakeModel:
            def __init__(self, name, device, compute_type):
                calls.append((device, compute_type))
                if device == "cuda":
                    raise RuntimeError("CUDA runtime unavailable")
            def transcribe(self, *args, **kwargs):
                return ([SimpleNamespace(start=0, end=2, text="hello", words=[])],
                        SimpleNamespace(language="en", language_probability=0.99))
        with patch.object(engine, "WhisperModel", FakeModel):
            result = engine.transcribe(Path("fake.mp4"), "tiny", "hybrid", "int8")
        self.assertEqual(calls, [("cuda", "float16"), ("cpu", "int8")])
        self.assertEqual(result[0].text, "hello")

    def test_explicit_cpu_does_not_attempt_cuda(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from clipforge import engine
        calls = []
        class FakeModel:
            def __init__(self, name, device, compute_type): calls.append((device, compute_type))
            def transcribe(self, *args, **kwargs):
                return ([SimpleNamespace(start=0, end=2, text="hello", words=[])], SimpleNamespace(language="en", language_probability=1.0))
        with patch.object(engine, "WhisperModel", FakeModel):
            engine.transcribe(Path("fake.mp4"), "tiny", "cpu", "int8")
        self.assertEqual(calls, [("cpu", "int8")])


class UnicodePromptTests(unittest.TestCase):
    def test_hindi_prompt_matches_unicode_transcript(self):
        from clipforge.engine import analyze_candidate
        _score, features, _reason = analyze_candidate("यह वीडियो सीक्रेट बताता है", 12, "वीडियो सीक्रेट")
        self.assertEqual(features["prompt_relevance"], 1.0)

    def test_accented_latin_tokens_do_not_fragment(self):
        from clipforge.engine import analyze_candidate
        _score, features, _reason = analyze_candidate("La edición y el código importan", 12, "edición código")
        self.assertEqual(features["prompt_relevance"], 1.0)


class OversizedWordSegmentTests(unittest.TestCase):
    def test_oversized_word_timed_segment_splits_at_word_boundaries(self):
        from clipforge.engine import WordTiming
        words = [WordTiming(float(i), float(i + 1), f"word{i}.") for i in range(60)]
        segment = SpeechSegment(0, 60, " ".join(word.word for word in words), words)
        candidates = make_candidates([segment], 20, 30, step=1)
        self.assertGreaterEqual(len(candidates), 2)
        self.assertTrue(all(20 <= item.end - item.start <= 30 for item in candidates))
        self.assertTrue(all(item.text for item in candidates))

    def test_oversized_segment_without_word_timing_is_skipped(self):
        candidates = make_candidates([SpeechSegment(0, 60, "long unaligned segment")], 20, 30)
        self.assertEqual(candidates, [])


class SubtitleOverlapTests(unittest.TestCase):
    def test_overlapping_word_cues_are_clamped_to_non_overlapping_times(self):
        from clipforge.engine import WordTiming
        segments = [
            SpeechSegment(0, 3, "first words", [WordTiming(0, 2, "first"), WordTiming(1, 3, "words")]),
            SpeechSegment(2, 5, "second words", [WordTiming(2, 4, "second"), WordTiming(3, 5, "words")]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "overlap.srt"
            write_srt(segments, 0, 5, output)
            cues = output.read_text(encoding="utf-8").strip().split("\n\n")
            times = []
            for cue in cues:
                timing = cue.splitlines()[1]
                left, right = timing.split(" --> ")
                def ms(value):
                    hms, milli = value.split(",")
                    h, m, sec = map(int, hms.split(":"))
                    return ((h * 60 + m) * 60 + sec) * 1000 + int(milli)
                times.append((ms(left), ms(right)))
            self.assertTrue(all(a[1] <= b[0] for a, b in zip(times, times[1:])))

    def test_clamped_cues_never_extend_beyond_clip_duration(self):
        from clipforge.engine import WordTiming
        segment = SpeechSegment(0, 5, "last word", [WordTiming(4.95, 5.0, "last")])
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "boundary.srt"
            write_srt([segment], 0, 5, output)
            cue = output.read_text(encoding="utf-8").splitlines()[1]
            _start, end_time = cue.split(" --> ")
            self.assertEqual(end_time, "00:00:05,000")



class SemanticRankingOptInTests(unittest.TestCase):
    def test_semantic_similarity_is_blended_only_when_model_is_explicit(self):
        from unittest.mock import patch
        segments = [SpeechSegment(0, 12, "A discussion about quantum computers and future technology.")]
        with patch("clipforge.semantic.semantic_similarity", return_value=0.9) as similarity:
            candidates = make_candidates(segments, 10, 20, prompt="quantum computers", semantic_model="local-model")
        self.assertTrue(candidates)
        similarity.assert_called_once()
        self.assertIn("semantic_similarity", candidates[0].features)

class AspectRatioTests(unittest.TestCase):
    def test_aspect_ratio_dimensions_when_not_explicit(self):
        from clipforge.engine import resolve_output_dimensions
        self.assertEqual(resolve_output_dimensions("16:9"), (1920, 1080))
        self.assertEqual(resolve_output_dimensions("1:1"), (1920, 1920))
        self.assertEqual(resolve_output_dimensions("4:5"), (1536, 1920))

    def test_explicit_dimensions_are_preserved(self):
        from clipforge.engine import resolve_output_dimensions
        self.assertEqual(resolve_output_dimensions("16:9", 1280, 720), (1280, 720))
        self.assertEqual(resolve_output_dimensions("16:9", 1280, None), (1280, 720))


class TranscriptCacheTests(unittest.TestCase):
    def test_transcript_json_round_trip_preserves_word_timings(self):
        from clipforge.engine import load_transcript, save_transcript, WordTiming
        segment = SpeechSegment(0, 2, "Hello world", [WordTiming(0, 0.8, "Hello"), WordTiming(0.9, 2, "world")])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "transcript.json"
            save_transcript([segment], path)
            self.assertEqual(load_transcript(path), [segment])

    def test_invalid_transcript_is_rejected(self):
        from clipforge.engine import load_transcript
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text('[{"start": 2, "end": 1, "text": "bad"}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid segment"):
                load_transcript(path)

    def test_cache_metadata_only_matches_unchanged_source(self):
        from clipforge.engine import save_transcript, transcript_matches_source
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.mp4"
            source.write_bytes(b"source")
            cache = Path(folder) / "transcript.json"
            save_transcript([SpeechSegment(0, 1, "hello")], cache, source=source)
            self.assertTrue(transcript_matches_source(cache, source))
            source.write_bytes(b"changed source")
            self.assertFalse(transcript_matches_source(cache, source))

    def test_ffmpeg_progress_parser(self):
        from clipforge.engine import parse_ffmpeg_progress
        self.assertAlmostEqual(parse_ffmpeg_progress("out_time_us=5000000\nprogress=continue", 10), 0.5)
        self.assertEqual(parse_ffmpeg_progress("progress=end", 10), 0.0)
