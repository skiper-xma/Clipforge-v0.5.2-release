"""FFmpeg-backed shot-boundary detection for visual clip analysis.

This detects abrupt visual changes, not semantic scenes. Results are useful
signals for candidate boundaries and thumbnail selection, not final AI edits.
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path

_PTS_TIME = re.compile(r"pts_time:([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)")


def detect_scene_changes(
    video_path: str | Path,
    *,
    threshold: float = 0.30,
    min_interval: float = 0.50,
    timeout: float = 180.0,
    ffmpeg_path: str | None = None,
) -> list[float]:
    """Return scene-change timestamps in seconds using FFmpeg's scene score."""
    source = Path(video_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(source)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError("Scene threshold must be finite and in the range (0, 1].")
    if isinstance(min_interval, bool) or not isinstance(min_interval, (int, float)) or not math.isfinite(min_interval) or min_interval < 0:
        raise ValueError("Minimum scene interval must be finite and non-negative.")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be finite and positive.")
    executable = ffmpeg_path or shutil.which("ffmpeg")
    if not executable:
        raise FileNotFoundError("FFmpeg was not found on PATH.")

    command = [
        executable, "-hide_banner", "-nostats", "-i", str(source),
        "-an", "-sn", "-dn", "-vf", f"select='gt(scene,{float(threshold):.6f})',showinfo",
        "-f", "null", "-",
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=float(timeout), check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Scene detection timed out after {float(timeout):g}s for {source.name}."
        ) from exc
    # FFmpeg may return nonzero for malformed or unsupported media. Do not
    # silently report an empty detection list for an actual decode failure.
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        message = detail[-1] if detail else "Unknown FFmpeg error"
        raise RuntimeError(f"Scene detection failed: {message}")

    timestamps: list[float] = []
    for match in _PTS_TIME.finditer(result.stderr):
        try:
            timestamp = float(match.group(1))
        except ValueError:
            continue
        if not math.isfinite(timestamp) or timestamp < 0:
            continue
        if not timestamps or timestamp - timestamps[-1] >= min_interval:
            timestamps.append(timestamp)
    return timestamps
