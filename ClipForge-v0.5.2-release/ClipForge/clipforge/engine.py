from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None


@dataclass
class WordTiming:
    start: float
    end: float
    word: str


@dataclass
class SpeechSegment:
    start: float
    end: float
    text: str
    words: list[WordTiming] = field(default_factory=list)


@dataclass
class Candidate:
    start: float
    end: float
    score: float
    text: str
    reasons: str = ""
    features: dict[str, float] = field(default_factory=dict)


HOOK_TERMS = {
    "secret": 3, "mistake": 3, "never": 2, "always": 1, "truth": 2,
    "nobody": 2, "everyone": 1, "because": 1, "why": 1, "how": 1,
    "surprising": 3, "important": 2, "problem": 2, "solution": 2,
    "money": 1, "learned": 2, "realize": 2, "actually": 1,
    "instead": 1, "imagine": 2, "remember": 1, "believe": 1,
    "impossible": 2, "worst": 2, "best": 1, "fail": 2,
}
FILLER_PHRASES = ("um", "uh", "erm", "you know", "i mean", "sort of", "kind of")


def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg, add its bin folder to PATH, then reopen the terminal.")
    return exe


def clamp_transcript_timestamps(segments: Sequence[SpeechSegment], source_duration: float) -> list[SpeechSegment]:
    """Return finite, monotonic segment/word timings bounded to source duration."""
    if not math.isfinite(float(source_duration)) or source_duration < 0:
        raise ValueError("Source duration must be finite and non-negative")
    output: list[SpeechSegment] = []
    previous_segment_end = 0.0
    for segment in segments:
        if not (math.isfinite(float(segment.start)) and math.isfinite(float(segment.end))):
            continue
        start = min(source_duration, max(previous_segment_end, 0.0, float(segment.start)))
        end = min(source_duration, max(start, float(segment.end)))
        if end <= start or not segment.text.strip():
            continue
        words: list[WordTiming] = []
        previous_word_end = start
        for word in segment.words:
            if not (math.isfinite(float(word.start)) and math.isfinite(float(word.end))):
                continue
            word_start = min(end, max(previous_word_end, start, float(word.start)))
            word_end = min(end, max(word_start, float(word.end)))
            if word_end > word_start:
                words.append(WordTiming(word_start, word_end, word.word))
                previous_word_end = word_end
        output.append(SpeechSegment(start, end, segment.text, words))
        previous_segment_end = end
    return output


def transcribe(video: Path, model_name: str, device: str, compute_type: str) -> list[SpeechSegment]:
    if WhisperModel is None:
        raise RuntimeError("Missing faster-whisper. Run install.bat first.")
    requested_device = device
    devices = [("cuda", "float16"), ("cpu", "int8")] if device == "hybrid" else [(device, compute_type)]
    last_error: Exception | None = None
    for active_device, active_compute in devices:
        try:
            print(f"Loading Whisper model '{model_name}' ({active_device}/{active_compute})...")
            model = WhisperModel(model_name, device=active_device, compute_type=active_compute)
            segment_stream, info = model.transcribe(str(video), beam_size=3, vad_filter=True, word_timestamps=True)
            # Consume inside the fallback boundary because Faster-Whisper can
            # raise lazy decode errors while iterating. Segment end timestamps
            # provide live progress when media duration is available.
            segments = []
            media_duration = getattr(info, "duration", None)
            for decoded_segment in segment_stream:
                segments.append(decoded_segment)
                if isinstance(media_duration, (int, float)) and media_duration > 0:
                    fraction = min(1.0, max(0.0, float(decoded_segment.end) / media_duration))
                    print(f"CLIPFORGE_PROGRESS|transcription|{fraction:.4f}", flush=True)
            if requested_device == "hybrid":
                print(f"Hybrid mode selected {active_device.upper()} for transcription.")
            break
        except Exception as exc:
            last_error = exc
            if requested_device != "hybrid" or active_device == "cpu":
                raise
            print(f"CUDA unavailable or failed ({exc}); falling back to CPU/INT8.")
    else:
        raise RuntimeError(f"Hybrid transcription failed: {last_error}")
    print(f"Detected language: {info.language} (confidence {info.language_probability:.2f})")
    raw_result: list[SpeechSegment] = []
    for seg in segments:
        text = (seg.text or "").strip()
        start, end = float(seg.start), float(seg.end)
        if not (math.isfinite(start) and math.isfinite(end)) or not text or end <= start:
            continue
        words: list[WordTiming] = []
        for word in (getattr(seg, "words", None) or []):
            word_text = (getattr(word, "word", "") or "").strip()
            word_start, word_end = getattr(word, "start", None), getattr(word, "end", None)
            if word_text and word_start is not None and word_end is not None:
                word_start, word_end = float(word_start), float(word_end)
                if math.isfinite(word_start) and math.isfinite(word_end) and word_end > word_start:
                    words.append(WordTiming(word_start, word_end, word_text))
        raw_result.append(SpeechSegment(start, end, text, words))
    duration_limit = (float(media_duration) if isinstance(media_duration, (int, float))
                      and math.isfinite(float(media_duration)) and float(media_duration) >= 0 else float("inf"))
    result = clamp_transcript_timestamps(raw_result, duration_limit if math.isfinite(duration_limit) else
                                         max((item.end for item in raw_result), default=0.0))
    if result:
        print("CLIPFORGE_PROGRESS|transcription|1.0000", flush=True)
    return result


def score_text(text: str, duration: float) -> tuple[float, str]:
    words = re.findall(r"[\w']+", text.lower())
    if not words or duration <= 0:
        return 0.0, "No usable speech"
    score = sum(HOOK_TERMS.get(word, 0) for word in words)
    reasons: list[str] = []
    hooks = [w for w in words if w in HOOK_TERMS]
    if hooks:
        reasons.append("hook language")
    if "?" in text:
        score += 2.0
        reasons.append("question")
    if "!" in text:
        score += 1.0
        reasons.append("emphasis")
    if re.search(r"\b\d+(?:[.,]\d+)?%?\b", text):
        score += 1.0
        reasons.append("specific number")
    if re.search(r"\b(but|however|although|except|until)\b", text, re.I):
        score += 1.0
        reasons.append("contrast")
    score += min(len(words) / 45.0, 2.5)
    lower = text.lower()
    filler_count = sum(len(re.findall(r"(?<!\w)" + re.escape(p) + r"(?!\w)", lower)) for p in FILLER_PHRASES)
    if filler_count:
        score -= min(filler_count * 0.12, 1.2)
        reasons.append("some filler speech")
    wpm = len(words) / duration * 60
    if 105 <= wpm <= 190:
        score += 1.0
        reasons.append("steady speaking pace")
    if duration < 12:
        score -= 1.0
    return round(max(0.0, score), 3), ", ".join(reasons) or "general speech"


def analyze_candidate(text: str, duration: float, prompt: str = "") -> tuple[float, dict[str, float], str]:
    """Return a transparent multi-signal score; values are heuristics, not virality predictions."""
    base, base_reason = score_text(text, duration)
    tokens = {token for token in re.findall(r"[\w']+", text.lower(), flags=re.UNICODE) if token != "_"}
    prompt_tokens = {token for token in re.findall(r"[\w']+", prompt.lower(), flags=re.UNICODE) if token != "_"}
    relevance = (len(tokens & prompt_tokens) / len(prompt_tokens)) if prompt_tokens else 0.0

    lower = text.strip().lower()
    completeness = 0.0
    if re.search(r"[.!?][\"']?$", lower):
        completeness += 0.55
    if len(tokens) >= 18:
        completeness += 0.25
    if not re.match(r"^(and|but|so|because|which|that|or)\b", lower):
        completeness += 0.20
    completeness = min(1.0, completeness)

    structure = 0.0
    if re.search(r"\b(first|then|finally|therefore|the result|in conclusion)\b", lower):
        structure += 0.5
    if re.search(r"\b(because|so that|which means|the reason)\b", lower):
        structure += 0.5

    # Prompt relevance contributes only when a prompt is supplied.
    total = base + completeness * 1.5 + structure * 0.75
    if prompt_tokens:
        total += relevance * 8.0
    reasons = [base_reason, f"narrative completeness {completeness:.0%}"]
    if structure:
        reasons.append("explanatory structure")
    if prompt_tokens:
        reasons.append(f"prompt relevance {relevance:.0%}")
    return round(total, 3), {"transcript_signal": base, "prompt_relevance": round(relevance, 3),
                            "narrative_completeness": round(completeness, 3),
                            "explanatory_structure": round(structure, 3)}, ", ".join(reasons)


def _split_oversized_segment(segment: SpeechSegment, min_len: float, max_len: float) -> list[SpeechSegment]:
    """Split a long word-timed ASR segment into aligned, bounded speech chunks."""
    words = sorted((word for word in segment.words
                    if word.word.strip() and math.isfinite(word.start) and math.isfinite(word.end)
                    and word.end > word.start and word.end > segment.start and word.start < segment.end),
                   key=lambda word: (word.start, word.end))
    if not words:
        return []
    chunks: list[list[WordTiming]] = []
    current: list[WordTiming] = []
    for word in words:
        if current and word.end - current[0].start > max_len:
            # Prefer the latest punctuation boundary within the current chunk.
            punctuation = [i for i, item in enumerate(current) if re.search(r"[.!?][\"']?$", item.word)]
            if punctuation and punctuation[-1] >= max(0, len(current) // 2 - 1):
                cut = punctuation[-1] + 1
                chunks.append(current[:cut])
                current = current[cut:]
            else:
                chunks.append(current)
                current = []
        current.append(word)
    if current:
        chunks.append(current)
    # Avoid tiny trailing fragments by merging with the previous chunk when possible.
    if len(chunks) > 1 and chunks[-1][-1].end - chunks[-1][0].start < min_len:
        merged = chunks[-2] + chunks[-1]
        if merged[-1].end - merged[0].start <= max_len:
            chunks[-2:] = [merged]
    result: list[SpeechSegment] = []
    for chunk in chunks:
        start, end = max(segment.start, chunk[0].start), min(segment.end, chunk[-1].end)
        if min_len <= end - start <= max_len:
            result.append(SpeechSegment(start, end, " ".join(word.word for word in chunk).strip(), list(chunk)))
    return result


def make_candidates(segments: Sequence[SpeechSegment], min_len: float, max_len: float,
                    step: float | None = None, max_gap: float = 2.2, prompt: str = "",
                    semantic_model: str | None = None) -> list[Candidate]:
    """Build bounded, overlapping transcript windows and suppress near-duplicates."""
    if not all(math.isfinite(v) for v in (min_len, max_len, max_gap)):
        raise ValueError("Clip lengths and maximum speech gap must be finite numbers.")
    if min_len <= 0 or max_len < min_len:
        raise ValueError("Clip lengths must satisfy 0 < min-seconds <= max-seconds.")
    if max_gap < 0:
        raise ValueError("Maximum speech gap cannot be negative.")
    valid = sorted(
        (segment for segment in segments if segment.text.strip() and math.isfinite(segment.start)
         and math.isfinite(segment.end) and segment.end > segment.start >= 0),
        key=lambda segment: segment.start,
    )
    # Preserve the original fast path for ordinary Whisper segments. Only
    # allocate and re-sort an expanded list when oversized aligned segments
    # actually need splitting.
    if any(segment.end - segment.start > max_len for segment in valid):
        expanded: list[SpeechSegment] = []
        for segment in valid:
            if segment.end - segment.start > max_len:
                expanded.extend(_split_oversized_segment(segment, min_len, max_len))
            else:
                expanded.append(segment)
        valid = sorted(expanded, key=lambda segment: segment.start)
    if not valid:
        return []
    step = max(min_len / 2, 8.0) if step is None else step
    if not math.isfinite(step) or step <= 0:
        raise ValueError("Window step must be a finite positive number.")

    # Keep candidate starts spaced by the requested step. This prevents dense
    # ASR output from creating dozens of near-identical windows.
    starts: list[SpeechSegment] = []
    next_start = -math.inf
    for segment in valid:
        if segment.start + 1e-9 >= next_start:
            starts.append(segment)
            next_start = segment.start + step

    raw: list[Candidate] = []
    valid_positions = {id(segment): index for index, segment in enumerate(valid)}
    for first in starts:
        i = valid_positions[id(first)]
        start = first.start
        end = first.end
        pieces = [first.text]
        if end - start > max_len:
            # Segment-level ASR has no word timing, so trimming the media would leave
            # a misleading full-segment transcript. Skip rather than fabricate alignment.
            continue
        if end - start < min_len:
            for nxt in valid[i + 1:]:
                if nxt.start - end > max_gap:
                    break
                if nxt.end - start > max_len:
                    break
                pieces.append(nxt.text)
                end = max(end, nxt.end)
                if end - start >= min_len and re.search(r"[.!?][\"']?$", " ".join(pieces)):
                    break
        duration = end - start
        if min_len <= duration <= max_len:
            text = " ".join(pieces).strip()
            score, features, reasons = analyze_candidate(text, duration, prompt)
            if semantic_model and prompt.strip():
                from .semantic import semantic_similarity
                similarity = semantic_similarity(prompt, text, model_name=semantic_model)
                if similarity is not None:
                    semantic_score = min(1.0, max(0.0, (similarity + 1.0) / 2.0))
                    lexical = features.get("prompt_relevance", 0.0)
                    blended = lexical * 0.65 + semantic_score * 0.35
                    score += (blended - lexical) * 8.0
                    features["semantic_similarity"] = round(semantic_score, 3)
                    features["prompt_relevance"] = round(blended, 3)
                    reasons += f", semantic relevance {semantic_score:.0%}"
            # A prompt is a ranking hint, not a hard filter: transcript wording
            # may be a paraphrase of the user's request. Keep zero-overlap
            # candidates available as fallbacks rather than returning no clips.
            raw.append(Candidate(round(start, 3), round(end, 3), score, text, reasons, features))

    # Deduplicate by temporal intersection-over-union, retaining the highest score.
    raw.sort(key=lambda c: c.score, reverse=True)
    kept: list[Candidate] = []
    for candidate in raw:
        duplicate = False
        for existing in kept:
            intersection = max(0.0, min(candidate.end, existing.end) - max(candidate.start, existing.start))
            union = max(candidate.end, existing.end) - min(candidate.start, existing.start)
            if union > 0 and intersection / union >= 0.65:
                duplicate = True
                break
        if not duplicate:
            kept.append(candidate)
    return sorted(kept, key=lambda c: c.start)


def write_srt(segments: Sequence[SpeechSegment], start: float, end: float, path: Path) -> None:
    """Write readable captions, using Whisper word timing when available."""
    entries: list[tuple[float, float, str]] = []
    for seg in segments:
        clip_start, clip_end = max(seg.start, start), min(seg.end, end)
        if clip_end <= clip_start:
            continue
        timed_words = [w for w in seg.words if w.word.strip() and math.isfinite(w.start)
                       and math.isfinite(w.end) and w.end > w.start
                       and w.end > clip_start and w.start < clip_end]
        if timed_words:
            chunk: list[WordTiming] = []
            for word in timed_words:
                if chunk and (len(chunk) >= 5 or len(" ".join(w.word for w in chunk + [word])) > 34
                              or re.search(r"[.!?]$", chunk[-1].word)):
                    entries.append((max(clip_start, chunk[0].start) - start,
                                    min(clip_end, chunk[-1].end) - start,
                                    " ".join(w.word for w in chunk).strip()))
                    chunk = []
                chunk.append(word)
            if chunk:
                entries.append((max(clip_start, chunk[0].start) - start,
                                min(clip_end, chunk[-1].end) - start,
                                " ".join(w.word for w in chunk).strip()))
            continue

        # Fallback for transcripts without word alignment (e.g. imported test data).
        words = seg.text.split()
        chunks: list[str] = []
        current: list[str] = []
        for word in words:
            if current and len(" ".join(current + [word])) > 42:
                chunks.append(" ".join(current))
                current = []
            current.append(word)
        if current:
            chunks.append(" ".join(current))
        weights = [max(1, len(chunk)) for chunk in chunks]
        total_weight = sum(weights)
        cursor = clip_start
        for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
            chunk_end = clip_end if idx == len(chunks) - 1 else cursor + (clip_end - clip_start) * weight / total_weight
            entries.append((cursor - start, chunk_end - start, chunk))
            cursor = chunk_end

    # Sort and clamp cues to the preceding cue's end. Work in integer
    # milliseconds so rounded SRT timestamps cannot overlap either.
    entries.sort(key=lambda item: (item[0], item[1]))
    def stamp_ms(total_ms: int) -> str:
        total_seconds, millis = divmod(total_ms, 1000)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"

    lines: list[str] = []
    previous_end_ms = 0
    clip_duration_ms = max(0, int(round((end - start) * 1000)))
    for a, b, text in entries:
        start_ms = max(int(round(a * 1000)), previous_end_ms)
        if start_ms >= clip_duration_ms:
            continue
        end_ms = min(clip_duration_ms, max(int(round(b * 1000)), start_ms + 80))
        if end_ms <= start_ms:
            continue
        lines.extend([str(len(lines) // 4 + 1),
                      f"{stamp_ms(start_ms)} --> {stamp_ms(end_ms)}", text, ""])
        previous_end_ms = end_ms
    path.write_text("\n".join(lines), encoding="utf-8")


def load_transcript(path: Path) -> list[SpeechSegment]:
    """Load a cached transcript JSON without invoking Whisper."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError("Transcript JSON must contain a list of segments.")
        result: list[SpeechSegment] = []
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("Transcript entries must be objects.")
            words = [WordTiming(float(w["start"]), float(w["end"]), str(w["word"]))
                     for w in item.get("words", [])]
            segment = SpeechSegment(float(item["start"]), float(item["end"]), str(item["text"]), words)
            if not math.isfinite(segment.start) or not math.isfinite(segment.end) or segment.start < 0 or segment.end <= segment.start:
                raise ValueError("Transcript contains invalid segment timestamps.")
            if any(not math.isfinite(w.start) or not math.isfinite(w.end) or w.end <= w.start for w in words):
                raise ValueError("Transcript contains invalid word timestamps.")
            result.append(segment)
        return result
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError(f"Could not load transcript {path}: {exc}") from exc


def save_transcript(segments: Sequence[SpeechSegment], path: Path, source: Path | None = None) -> None:
    """Atomically persist reusable Whisper output and optional source identity."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".transcript-", suffix=".tmp", delete=False) as handle:
            temp_path = Path(handle.name)
            json.dump([asdict(item) for item in segments], handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
        temp_path.replace(path)
        if source is not None:
            stat = source.stat()
            metadata = {"source": str(source.resolve()), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
            path.with_name(path.stem + ".meta.json").write_text(
                json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def transcript_matches_source(path: Path, source: Path) -> bool:
    """Check the cache sidecar against the selected source file."""
    try:
        metadata = json.loads(path.with_name(path.stem + ".meta.json").read_text(encoding="utf-8"))
        stat = source.stat()
        return (metadata.get("source") == str(source.resolve()) and metadata.get("size") == stat.st_size
                and metadata.get("mtime_ns") == stat.st_mtime_ns)
    except (OSError, ValueError, TypeError, AttributeError):
        return False


@lru_cache(maxsize=8)
def available_h264_encoders(ffmpeg: str) -> frozenset[str]:
    """Return encoders advertised by the installed FFmpeg build."""
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return frozenset({"libx264"})
    listing = (result.stdout or "") + "\n" + (result.stderr or "")
    names = ("h264_nvenc", "h264_qsv", "h264_amf", "libx264")
    found = {name for name in names if re.search(r"\b" + re.escape(name) + r"\b", listing)}
    return frozenset(found or {"libx264"})


def parse_ffmpeg_progress(progress_text: str, duration: float) -> float:
    """Parse FFmpeg progress output into a clamped 0..1 fraction."""
    if not math.isfinite(duration) or duration <= 0:
        return 0.0
    values = re.findall(r"(?:out_time_us|out_time_ms)=(\d+)", progress_text)
    return min(1.0, max(0.0, int(values[-1]) / 1_000_000 / duration)) if values else 0.0


def _smart_face_filter(video: Path, candidate: Candidate, width: int, height: int) -> str:
    """Sample face centers and build a smoothed, clamped dynamic crop filter."""
    from .media import probe_video
    from .reframing import face_center, crop_trajectory_expression
    from .optional_media import extract_png
    info = probe_video(video)
    if not info.width or not info.height:
        return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
    import tempfile
    centers: list[tuple[float, float]] = []
    duration = candidate.end - candidate.start
    with tempfile.TemporaryDirectory(prefix="clipforge-face-") as folder:
        for index in range(5):
            timestamp = candidate.start + duration * index / 4
            try:
                image = Path(folder) / f"sample-{index}.png"
                image.write_bytes(extract_png(video, timestamp, width=960))
                center = face_center(image)
                if center is not None: centers.append(center)
            except Exception:
                continue
    if not centers:
        return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
    ratio = width / height
    crop_w = min(info.width, int(info.height * ratio))
    crop_h = min(info.height, int(info.width / ratio))
    trajectory = crop_trajectory_expression(centers, source_width=info.width, source_height=info.height,
                                            crop_width=crop_w, crop_height=crop_h, duration=duration)
    if not trajectory:
        return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
    x_expr, y_expr = trajectory
    return f"crop={crop_w}:{crop_h}:x='{x_expr}':y='{y_expr}',scale={width}:{height},setsar=1"


def run_ffmpeg(ffmpeg: str, video: Path, candidate: Candidate, out: Path,
               width: int, height: int, subtitles: Path | None = None, *,
               framing: str = "center-crop", normalize_audio: bool = False,
               encoder: str = "auto") -> None:
    if not video.is_file():
        raise FileNotFoundError(f"Input video does not exist: {video}")
    if not math.isfinite(candidate.start) or not math.isfinite(candidate.end):
        raise ValueError("Clip timestamps must be finite numbers.")
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("Output dimensions must be positive even numbers.")
    duration = candidate.end - candidate.start
    if duration <= 0:
        raise ValueError("Candidate duration must be positive.")
    if framing not in {"center-crop", "blur-fill", "smart-face"}:
        raise ValueError("Framing must be 'center-crop', 'blur-fill', or 'smart-face'.")
    if encoder not in {"auto", "libx264"}:
        raise ValueError("Encoder must be 'auto' or 'libx264'.")
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary_subtitle: Path | None = None
    try:
        video_filter = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
        if framing == "smart-face":
            video_filter = _smart_face_filter(video, candidate, width, height)
        graph = ""
        map_video = ""
        if framing == "blur-fill":
            graph = (f"[0:v]split=2[bg][fg];"
                     f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},boxblur=24:12[background];"
                     f"[fg]scale={width}:{height}:force_original_aspect_ratio=decrease[foreground];"
                     f"[background][foreground]overlay=(W-w)/2:(H-h)/2,setsar=1[base]")
        if subtitles:
            with tempfile.NamedTemporaryFile(prefix="cf_sub_", suffix=subtitles.suffix or ".srt", delete=False) as handle:
                temporary_subtitle = Path(handle.name)
            shutil.copyfile(subtitles, temporary_subtitle)
            sub = str(temporary_subtitle.resolve()).replace("\\", "/").replace(":", r"\:")
            if framing == "blur-fill":
                graph += f";[base]subtitles='{sub}'[vout]"
                map_video = "[vout]"
            else:
                video_filter += f",subtitles='{sub}'"
        elif framing == "blur-fill":
            map_video = "[base]"

        if encoder == "auto":
            from .diagnostics import probe_h264_encoder
            probe = probe_h264_encoder(ffmpeg)
            preferred = probe.detail.split(" ", 1)[0] if probe.status == "ready" else "libx264"
            if preferred not in {"h264_nvenc", "h264_qsv", "h264_amf", "libx264"}:
                preferred = "libx264"
            if preferred == "libx264":
                print("Hardware H.264 encoder probe unavailable; using libx264 CPU fallback.")
        else:
            preferred = "libx264"
        attempts = [preferred] + (["libx264"] if preferred != "libx264" else [])
        for selected in attempts:
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{candidate.start:.3f}",
                   "-i", str(video), "-t", f"{duration:.3f}"]
            if graph:
                cmd += ["-filter_complex", graph, "-map", map_video, "-map", "0:a?"]
            else:
                cmd += ["-vf", video_filter]
            cmd += ["-c:v", selected]
            if selected == "libx264":
                cmd += ["-preset", "veryfast", "-crf", "23"]
            elif selected == "h264_nvenc":
                cmd += ["-preset", "p4", "-cq", "23"]
            elif selected == "h264_qsv":
                cmd += ["-global_quality", "23"]
            else:
                cmd += ["-quality", "speed"]
            cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k"]
            if normalize_audio:
                cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]
            cmd += ["-movflags", "+faststart", str(out)]
            cmd[-1:-1] = ["-progress", "pipe:1", "-nostats"]
            try:
                process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, encoding="utf-8", errors="replace", bufsize=1)
                diagnostic_tail: list[str] = []
                if process.stdout is not None:
                    with process.stdout:
                        for line in process.stdout:
                            line = line.strip()
                            if line.startswith("out_time_ms="):
                                try:
                                    fraction = min(1.0, max(0.0, int(line.split("=", 1)[1]) / 1_000_000 / duration))
                                    print(f"CLIPFORGE_PROGRESS|export|{fraction:.4f}", flush=True)
                                except ValueError:
                                    pass
                            elif line:
                                diagnostic_tail.append(line)
                                diagnostic_tail = diagnostic_tail[-30:]
                return_code = process.wait()
                if return_code == 0:
                    print("CLIPFORGE_PROGRESS|export|1.0000", flush=True)
                    return
                detail = "\n".join(diagnostic_tail).strip() or f"FFmpeg exited with code {return_code}."
                raise RuntimeError(f"FFmpeg could not export {out.name}: {detail[-1200:]}")
            except (OSError, RuntimeError) as exc:
                if selected == "libx264":
                    raise RuntimeError(f"FFmpeg could not export {out.name}: {exc}") from exc
        raise RuntimeError("Hardware H.264 encoders failed and libx264 fallback was unavailable.")
    finally:
        if temporary_subtitle is not None:
            temporary_subtitle.unlink(missing_ok=True)

def resolve_output_dimensions(aspect_ratio: str, width: int | None = None,
                              height: int | None = None, long_edge: int = 1920) -> tuple[int, int]:
    """Resolve even output dimensions while preserving explicit overrides."""
    ratios = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5)}
    if aspect_ratio not in ratios:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    if isinstance(long_edge, bool) or not isinstance(long_edge, int) or long_edge <= 0 or long_edge % 2:
        raise ValueError("Long edge must be a positive even integer.")
    rw, rh = ratios[aspect_ratio]
    if width is None and height is None:
        if rw >= rh:
            width, height = long_edge, round(long_edge * rh / rw / 2) * 2
        else:
            height, width = long_edge, round(long_edge * rw / rh / 2) * 2
    elif width is None:
        width = round(height * rw / rh / 2) * 2
    elif height is None:
        height = round(width * rh / rw / 2) * 2
    if (isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int)
            or not isinstance(height, int) or width <= 0 or height <= 0 or width % 2 or height % 2):
        raise ValueError("Output dimensions must be positive even integers.")
    return width, height


def main() -> int:
    parser = argparse.ArgumentParser(description="ClipForge: local AI-assisted short clip generator")
    parser.add_argument("video", type=Path, help="Input video file")
    parser.add_argument("--model", default="tiny", help="Whisper model: tiny, base, small, medium, large-v3, distil-small.en")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda", "hybrid"])
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--clips", type=int, default=5)
    parser.add_argument("--min-seconds", type=float, default=20)
    parser.add_argument("--max-seconds", type=float, default=45)
    parser.add_argument("--step-seconds", type=float, default=None)
    parser.add_argument("--prompt", default="", help="Optional topic or moment description to prioritize")
    parser.add_argument("--aspect-ratio", default="9:16", choices=["9:16", "16:9", "1:1", "4:5"], help="Output aspect ratio")
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--long-edge", type=int, default=1920, help="Long output edge when dimensions are not specified")
    parser.add_argument("--burn-captions", action="store_true", help="Burn subtitles into video (requires FFmpeg subtitles support)")
    parser.add_argument("--caption-format", choices=["srt", "ass"], default="srt")
    parser.add_argument("--caption-preset", choices=["Clean", "Bold Pop", "Minimal Box", "Creator"], default="Clean")
    parser.add_argument("--transcript", type=Path, default=None, help="Transcript cache path; existing JSON is reused")
    parser.add_argument("--reuse-cached-transcript", action="store_true", help="Reuse output/transcript.json when available")
    parser.add_argument("--audio-normalize", action="store_true", help="Normalize audio to -14 LUFS")
    parser.add_argument("--framing", choices=["center-crop", "blur-fill", "smart-face"], default="center-crop")
    parser.add_argument("--semantic-model", default=None, help="Opt-in local sentence-transformers model path/name; never auto-downloaded")
    parser.add_argument("--encoder", choices=["auto", "libx264"], default="auto")
    parser.add_argument("--output", type=Path, default=Path("output"))
    args = parser.parse_args()

    if args.clips < 1 or args.clips > 100:
        parser.error("--clips must be between 1 and 100")
    timing_values = [args.min_seconds, args.max_seconds]
    if args.step_seconds is not None:
        timing_values.append(args.step_seconds)
    if not all(math.isfinite(value) for value in timing_values):
        parser.error("Clip timing values must be finite numbers.")
    if args.min_seconds <= 0 or args.max_seconds < args.min_seconds:
        parser.error("Require 0 < --min-seconds <= --max-seconds")
    if args.step_seconds is not None and args.step_seconds <= 0:
        parser.error("--step-seconds must be positive")
    video = args.video.resolve()
    if not video.is_file():
        parser.error(f"Video does not exist: {video}")
    ffmpeg = require_ffmpeg()
    if args.output.exists() and not args.output.is_dir():
        parser.error(f"Output path is a file, not a folder: {args.output}")
    args.output.mkdir(parents=True, exist_ok=True)

    try:
        args.width, args.height = resolve_output_dimensions(
            args.aspect_ratio, args.width, args.height, args.long_edge
        )
    except ValueError as exc:
        parser.error(str(exc))
    if args.model not in {"tiny", "base", "small", "medium", "large-v3", "distil-small.en"}:
        parser.error("Unsupported Whisper model name.")

    transcript_path = args.transcript.expanduser() if args.transcript else args.output / "transcript.json"
    reuse_cache = ((args.reuse_cached_transcript and transcript_matches_source(transcript_path, video)) or
                   (args.transcript is not None and transcript_path.is_file()))
    if reuse_cache and transcript_path.is_file():
        print(f"Reusing cached transcript: {transcript_path}")
        segments = load_transcript(transcript_path)
    else:
        segments = transcribe(video, args.model, args.device, args.compute_type)
        if segments:
            save_transcript(segments, transcript_path, source=video)
    if not segments:
        raise RuntimeError("No speech was detected. Try another video or check its audio.")
    candidates = make_candidates(segments, args.min_seconds, args.max_seconds, args.step_seconds,
                                 prompt=args.prompt, semantic_model=args.semantic_model)
    candidates = sorted(candidates, key=lambda c: c.score, reverse=True)[:args.clips]
    candidates.sort(key=lambda c: c.start)
    if not candidates:
        raise RuntimeError("Speech was transcribed, but no moments matched the requested clip duration. Try a shorter minimum duration or a different video.")

    rows: list[dict[str, object]] = []
    for number, cand in enumerate(candidates, 1):
        stem = f"clip_{number:02d}"
        srt_path = args.output / f"{stem}.srt"
        ass_path = args.output / f"{stem}.ass"
        out_path = args.output / f"{stem}.mp4"
        write_srt(segments, cand.start, cand.end, srt_path)
        caption_path = srt_path
        if args.caption_format == "ass":
            from .captions import write_ass
            write_ass(segments, cand.start, cand.end, ass_path, preset=args.caption_preset,
                      width=args.width, height=args.height)
            caption_path = ass_path
        subtitle_input = caption_path if args.burn_captions else None
        if args.framing == "center-crop" and not args.audio_normalize and args.encoder == "auto":
            run_ffmpeg(ffmpeg, video, cand, out_path, args.width, args.height, subtitle_input)
        else:
            run_ffmpeg(ffmpeg, video, cand, out_path, args.width, args.height, subtitle_input,
                       framing=args.framing, normalize_audio=args.audio_normalize, encoder=args.encoder)
        rows.append({"clip": out_path.name, "source": str(video),
                     "start_seconds": round(cand.start, 2), "end_seconds": round(cand.end, 2),
                     "duration_seconds": round(cand.end-cand.start, 2), "width": args.width,
                     "height": args.height, "framing": args.framing,
                     "score": cand.score, "score_reasons": cand.reasons,
                     "feature_scores": cand.features, "transcript_excerpt": cand.text})
        print(f"Created {out_path} (score {cand.score})")

    report_fields = ["clip", "source", "start_seconds", "end_seconds", "duration_seconds",
                     "width", "height", "framing", "score", "score_reasons", "feature_scores", "transcript_excerpt"]
    with (args.output / "clip_report.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=report_fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nDone. Created {len(rows)} clips in: {args.output.resolve()}")
    print("Automated scores are rough sorting hints, not predictions of virality. Review every clip before publishing.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()
        print(f"FFmpeg failed with exit code {exc.returncode}. {detail[-1500:]}", file=sys.stderr)
        raise SystemExit(2)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
