"""Validated, local export profiles for common short-form destinations."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class ExportPreset:
    key: str
    label: str
    width: int
    height: int
    fps: int = 30
    video_bitrate: str = "8M"

    def validate(self) -> None:
        if not self.key or not self.label:
            raise ValueError("Export preset needs a key and label")
        if self.width < 16 or self.height < 16 or self.width % 2 or self.height % 2:
            raise ValueError("Export dimensions must be even and at least 16px")
        if not 1 <= self.fps <= 120:
            raise ValueError("Export frame rate must be between 1 and 120")

PRESETS = {
    "shorts": ExportPreset("shorts", "YouTube Shorts · 9:16", 1080, 1920, 30, "12M"),
    "reels": ExportPreset("reels", "Instagram Reels · 9:16", 1080, 1920, 30, "12M"),
    "tiktok": ExportPreset("tiktok", "TikTok · 9:16", 1080, 1920, 30, "12M"),
    "landscape": ExportPreset("landscape", "YouTube · 16:9", 1920, 1080, 30, "16M"),
    "square": ExportPreset("square", "Square · 1:1", 1080, 1080, 30, "10M"),
}

def get_preset(key: str) -> ExportPreset:
    try: preset = PRESETS[key]
    except KeyError as exc: raise ValueError(f"Unknown export preset: {key}") from exc
    preset.validate()
    return preset
