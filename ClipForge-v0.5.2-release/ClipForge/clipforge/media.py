"""Lightweight media inspection using the FFmpeg tools already required by ClipForge."""
from __future__ import annotations

import json
import shutil
import math
from fractions import Fraction
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VideoInfo:
    duration_seconds: float | None
    width: int | None
    height: int | None
    size_bytes: int
    frame_rate_num: int | None = None
    frame_rate_den: int | None = None

    @property
    def frame_rate(self) -> float | None:
        if not self.frame_rate_num or not self.frame_rate_den:
            return None
        return self.frame_rate_num / self.frame_rate_den

    @property
    def display(self) -> str:
        parts = [f"{self.size_bytes / (1024 * 1024):.1f} MB"]
        if self.width and self.height:
            parts.append(f"{self.width} × {self.height}")
        if self.duration_seconds is not None:
            seconds = max(0, int(self.duration_seconds))
            minutes, seconds = divmod(seconds, 60)
            hours, minutes = divmod(minutes, 60)
            parts.append(f"{hours:d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:d}:{seconds:02d}")
        return "  ·  ".join(parts)


def probe_video(path: Path, timeout: float = 8.0) -> VideoInfo:
    """Read basic metadata. Missing ffprobe does not prevent selecting a video."""
    stat = path.stat()
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return VideoInfo(None, None, None, stat.st_size)
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height,avg_frame_rate,r_frame_rate:stream_tags=rotate:stream_side_data=rotation",
             "-of", "json", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return VideoInfo(None, None, None, stat.st_size)
    if result.returncode != 0:
        return VideoInfo(None, None, None, stat.st_size)
    try:
        data = json.loads(result.stdout)
        duration_raw = data.get("format", {}).get("duration")
        duration = float(duration_raw) if duration_raw is not None else None
        video_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        width, height = video_stream.get("width"), video_stream.get("height")
        rotation = 0.0
        for side_data in video_stream.get("side_data_list", []) or []:
            try:
                rotation = float(side_data.get("rotation", 0.0))
            except (TypeError, ValueError):
                continue
            if rotation:
                break
        if not rotation:
            try:
                rotation = float(video_stream.get("tags", {}).get("rotate", 0.0))
            except (TypeError, ValueError):
                rotation = 0.0
        if width and height and int(round(rotation / 90.0)) % 2:
            width, height = height, width
        rate_text = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")
        try:
            rate = Fraction(rate_text) if rate_text and rate_text != "0/0" else None
        except (ValueError, ZeroDivisionError):
            rate = None
        if rate is not None and (rate.numerator <= 0 or rate.denominator <= 0 or not math.isfinite(float(rate))):
            rate = None
        return VideoInfo(
            duration, int(width) if width else None, int(height) if height else None, stat.st_size,
            rate.numerator if rate else None, rate.denominator if rate else None,
        )
    except (ValueError, TypeError, json.JSONDecodeError):
        return VideoInfo(None, None, None, stat.st_size)
