"""Caption sidecar generation. ASS is supported by FFmpeg's subtitles filter."""
from __future__ import annotations

from pathlib import Path
import shutil
from typing import Sequence

from .engine import SpeechSegment

try:  # Optional parser/serializer; core writer remains stdlib-only.
    import pysubs2  # type: ignore
except ImportError:  # pragma: no cover - depends on host environment
    pysubs2 = None

def ellipsize_caption(text: str, max_width: float, measure) -> str:
    """Return a caption label guaranteed to fit its pill's measured width."""
    label = str(text).replace("\n", " ").strip()
    if max_width <= 0:
        return ""
    if measure(label) <= max_width:
        return label
    ellipsis = "…"
    while label and measure(label + ellipsis) > max_width:
        label = label[:-1]
    return label.rstrip() + ellipsis if label else (ellipsis if measure(ellipsis) <= max_width else "")


def resolve_caption_font(preferred: str | None = None) -> str:
    """Choose an installed deterministic sans font without requiring font packages."""
    import os
    import subprocess
    import platform
    from pathlib import Path
    requested = [preferred] if preferred else []
    candidates = requested + ["Arial", "Segoe UI", "DejaVu Sans", "Liberation Sans", "Noto Sans"]
    candidates = list(dict.fromkeys(item for item in candidates if item))
    if platform.system() == "Windows":
        roots = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
        available = {p.stem.casefold() for root in roots if root.exists() for p in root.glob("*")}
        aliases = {"arial": "Arial", "segoe ui": "Segoe UI", "dejavu sans": "DejaVu Sans",
                   "liberation sans": "Liberation Sans", "noto sans": "Noto Sans"}
        for name in candidates:
            if name.casefold() in available:
                return aliases.get(name.casefold(), name)
    else:
        fc_match = shutil.which("fc-match")
        if fc_match:
            for name in candidates:
                try:
                    result = subprocess.run([fc_match, "-f", "%{family}", name], capture_output=True,
                                            text=True, timeout=2, check=False)
                    family = (result.stdout or "").split(",")[0].strip()
                    if result.returncode == 0 and family and family.lower() != "sans-serif":
                        return family
                except (OSError, subprocess.TimeoutExpired):
                    break
    return "Arial"


ASS_PRESETS: dict[str, dict[str, str]] = {
    "Clean": {"font": "Arial", "size": "58", "primary": "&H00FFFFFF", "outline": "3"},
    "Bold Pop": {"font": "Arial", "size": "66", "primary": "&H0000FFFF", "secondary": "&H00FFFFFF", "outline": "5"},
    "Minimal Box": {"font": "Arial", "size": "54", "primary": "&H00FFFFFF", "outline": "1"},
    "Creator": {"font": "Arial", "size": "60", "primary": "&H00FFFFFF", "outline": "4"},
}


def write_ass(segments: Sequence[SpeechSegment], start: float, end: float, path: Path,
              *, preset: str = "Clean", width: int = 1080, height: int = 1920,
              safe_zone: bool = True) -> None:
    """Write styled ASS captions with per-word karaoke timing when available."""
    if preset not in ASS_PRESETS:
        raise ValueError(f"Unknown caption preset: {preset}")
    if end <= start or width <= 0 or height <= 0:
        raise ValueError("ASS caption range and dimensions must be positive.")
    style = dict(ASS_PRESETS[preset])
    style["font"] = resolve_caption_font(style.get("font"))
    margin_v = int(height * (0.30 if safe_zone else 0.08))
    header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{style['font']},{style['size']},{style['primary']},{style.get('secondary', '&H00FFFFFF')},&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,{style['outline']},2,2,70,70,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def stamp(value: float) -> str:
        centiseconds = max(0, int(round(value * 100)))
        seconds, cs = divmod(centiseconds, 100)
        hours, rem = divmod(seconds, 3600)
        minutes, sec = divmod(rem, 60)
        return f"{hours}:{minutes:02}:{sec:02}.{cs:02}"

    entries: list[tuple[float, float, str, list]] = []
    for segment in segments:
        left, right = max(start, segment.start), min(end, segment.end)
        if right <= left:
            continue
        words = [word for word in segment.words if word.word.strip() and word.end > left and word.start < right]
        if words:
            chunk: list = []
            for word in words:
                if chunk and (len(chunk) >= 5 or len(" ".join(w.word for w in chunk + [word])) > 34
                              or chunk[-1].word.rstrip().endswith((".", "!", "?"))):
                    entries.append((max(left, chunk[0].start), min(right, chunk[-1].end),
                                    " ".join(w.word for w in chunk).strip(), list(chunk)))
                    chunk = []
                chunk.append(word)
            if chunk:
                entries.append((max(left, chunk[0].start), min(right, chunk[-1].end),
                                " ".join(w.word for w in chunk).strip(), list(chunk)))
        else:
            raw_words = segment.text.split()
            chunks: list[str] = []
            current: list[str] = []
            for word in raw_words:
                if current and len(" ".join(current + [word])) > 42:
                    chunks.append(" ".join(current)); current = []
                current.append(word)
            if current: chunks.append(" ".join(current))
            weights = [max(1, len(chunk)) for chunk in chunks]
            total = sum(weights) or 1
            cursor = left
            for idx, (chunk, weight) in enumerate(zip(chunks, weights)):
                chunk_end = right if idx == len(chunks) - 1 else cursor + (right-left) * weight / total
                entries.append((cursor, chunk_end, chunk, [])); cursor = chunk_end

    # Match SRT's integer-centisecond overlap clamping so overlapping Whisper
    # segments cannot paint captions over one another or beyond the clip.
    entries.sort(key=lambda item: (item[0], item[1]))
    events: list[str] = []
    previous_end_cs = 0
    clip_end_cs = max(0, int(round((end - start) * 100)))
    y = int(height * (0.65 if safe_zone else 0.88))
    for cue_start, cue_end, caption, cue_words in entries:
        start_cs = max(int(round((cue_start - start) * 100)), previous_end_cs)
        end_cs = min(clip_end_cs, max(int(round((cue_end - start) * 100)), start_cs + 8))
        if start_cs >= clip_end_cs or end_cs <= start_cs:
            continue
        if preset == "Minimal Box":
            box_w, box_h = int(352 * width / 1080), int(55 * height / 1920)
            radius = max(3, int(18 * min(width / 1080, height / 1920)))
            rounded = ("{\\an5\\pos(" + str(width // 2) + "," + str(y) + ")"
                       "\\p1\\bord0\\shad0\\1c&H000000&\\1a&H99&}"
                       f"m {-box_w+radius} {-box_h} l {box_w-radius} {-box_h} "
                       f"b {box_w-radius+radius*0.552:.1f} {-box_h} {box_w} {-box_h+radius-radius*0.552:.1f} {box_w} {-box_h+radius} "
                       f"l {box_w} {box_h-radius} b {box_w} {box_h-radius+radius*0.552:.1f} {box_w-radius+radius*0.552:.1f} {box_h} {box_w-radius} {box_h} "
                       f"l {-box_w+radius} {box_h} b {-box_w+radius-radius*0.552:.1f} {box_h} {-box_w} {box_h-radius+radius*0.552:.1f} {-box_w} {box_h-radius} "
                       f"l {-box_w} {-box_h+radius} b {-box_w} {-box_h+radius-radius*0.552:.1f} {-box_w+radius-radius*0.552:.1f} {-box_h} {-box_w+radius} {-box_h} c{{\\p0}}")
            events.append(f"Dialogue: 0,{stamp(start_cs/100)},{stamp(end_cs/100)},Default,,0,0,0,,{rounded}")
        if caption and entries:
            text = caption.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
            # Karaoke tags are emitted when word-level timing is present.
            if cue_words:
                # Cue word timings are carried with their own segment chunk.
                parts = []
                for word in cue_words:
                    duration_cs = max(1, int(round((min(cue_end, word.end)-max(cue_start, word.start))*100)))
                    escaped = word.word.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
                    parts.append(f"{{\\k{duration_cs}}}{escaped}")
                if parts:
                    text = " ".join(parts)
            text = f"{{\\an5\\pos({width // 2},{y})}}{text}"
            events.append(f"Dialogue: 1,{stamp(start_cs/100)},{stamp(end_cs/100)},Default,,0,0,0,,{text}")
        previous_end_cs = end_cs
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "\n".join(events) + ("\n" if events else ""), encoding="utf-8-sig")
