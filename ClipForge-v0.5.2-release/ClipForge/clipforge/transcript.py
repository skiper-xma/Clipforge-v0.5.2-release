"""Editable, timing-preserving SRT transcript utilities for the editor."""
from __future__ import annotations

import re
import math
from pathlib import Path
from typing import Iterable

from .engine import SpeechSegment, WordTiming

_TIME = re.compile(r"^(\d{2,}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{2,}:\d{2}:\d{2}[,.]\d{1,3})")


def parse_timestamp(value: str) -> float:
    value = value.strip().replace(',', '.')
    hours, minutes, seconds = value.split(':')
    minutes_value, seconds_value = int(minutes), float(seconds)
    if minutes_value >= 60 or not 0 <= seconds_value < 60 or not math.isfinite(seconds_value):
        raise ValueError(f"Invalid timestamp: {value}")
    return int(hours) * 3600 + minutes_value * 60 + seconds_value


def format_timestamp(seconds: float) -> str:
    milliseconds = max(0, round(float(seconds) * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{millis:03}"


def parse_srt(text: str, *, offset: float = 0.0) -> list[SpeechSegment]:
    """Parse SRT cues into source-time segments; malformed cues are rejected."""
    blocks = re.split(r"\n\s*\n", text.replace('\r\n', '\n').replace('\r', '\n').strip())
    cues: list[SpeechSegment] = []
    for block in blocks:
        lines = [line.strip('\ufeff') for line in block.splitlines()]
        timing_index = next((i for i, line in enumerate(lines) if _TIME.match(line.strip())), None)
        if timing_index is None:
            continue
        match = _TIME.match(lines[timing_index].strip())
        assert match is not None
        start, end = parse_timestamp(match.group(1)) + offset, parse_timestamp(match.group(2)) + offset
        caption = '\n'.join(lines[timing_index + 1:]).strip()
        if not caption or start < 0 or end <= start:
            raise ValueError(f"Invalid SRT cue timing or empty caption: {block[:80]}")
        cues.append(SpeechSegment(start, end, caption))
    cues.sort(key=lambda cue: (cue.start, cue.end))
    if not cues and text.strip():
        raise ValueError("No valid SRT cues were found.")
    return cues


def write_srt_cues(cues: Iterable[SpeechSegment], clip_start: float, clip_end: float,
                   path: str | Path) -> Path:
    """Write each cue independently, preserving its timing relative to clip start."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for cue in cues:
        start = max(float(clip_start), float(cue.start))
        end = min(float(clip_end), float(cue.end))
        if end > start and cue.text.strip():
            entries.append((start - clip_start, end - clip_start, cue.text.strip()))
    entries.sort(key=lambda item: (item[0], item[1]))
    output: list[str] = []
    previous_end = 0.0
    for index, (start, end, text) in enumerate(entries, 1):
        start = max(start, previous_end)
        if end <= start:
            continue
        output.extend((str(index), f"{format_timestamp(start)} --> {format_timestamp(end)}", text, ""))
        previous_end = end
    target.write_text('\n'.join(output), encoding='utf-8')
    return target


def edit_word(cue: SpeechSegment, word_index: int, replacement: str) -> SpeechSegment:
    """Return a cue with one aligned word replaced, retaining its time range."""
    if not cue.words:
        raise ValueError("This cue has no word-level timing data.")
    if not 0 <= word_index < len(cue.words):
        raise IndexError(word_index)
    words = list(cue.words)
    old = words[word_index]
    replacement = replacement.strip()
    if not replacement:
        raise ValueError("A replacement word cannot be empty.")
    words[word_index] = WordTiming(old.start, old.end, replacement)
    return SpeechSegment(cue.start, cue.end, ' '.join(item.word for item in words).strip(), words)


def retime_word(cue: SpeechSegment, word_index: int, start: float, end: float) -> SpeechSegment:
    """Move one word's timing without allowing it to escape its cue/neighbours."""
    if not cue.words:
        raise ValueError("This cue has no word-level timing data.")
    if not 0 <= word_index < len(cue.words):
        raise IndexError(word_index)
    words = list(cue.words)
    lower = cue.start if word_index == 0 else words[word_index - 1].end
    upper = cue.end if word_index == len(words) - 1 else words[word_index + 1].start
    start, end = float(start), float(end)
    if not math.isfinite(start) or not math.isfinite(end) or start < lower or end > upper or end <= start:
        raise ValueError("Word timing must fit between adjacent words and inside its cue.")
    old = words[word_index]
    words[word_index] = WordTiming(start, end, old.word)
    return SpeechSegment(cue.start, cue.end, cue.text, words)
