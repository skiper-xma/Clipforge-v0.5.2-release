"""Versioned project persistence for ClipForge editing sessions.

Project files are portable JSON documents. Saves are atomic so an interrupted
write does not leave a half-written project behind.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any

from .timeline import Timeline, TimelineClip, TimelineTrack

PROJECT_FORMAT = "clipforge-project"
PROJECT_VERSION = 1


@dataclass(slots=True)
class ClipForgeProject:
    title: str = "Untitled project"
    timeline: Timeline = field(default_factory=Timeline)
    media_paths: list[str] = field(default_factory=list)
    export_settings: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("Project title is required.")
        if not isinstance(self.timeline, Timeline):
            raise ValueError("Project timeline is invalid.")
        if not isinstance(self.timeline.tracks, list):
            raise ValueError("Timeline tracks must be a list.")
        if not isinstance(self.timeline.frame_rate, (int, float)) or isinstance(self.timeline.frame_rate, bool):
            raise ValueError("Timeline frame rate must be numeric.")
        if not math.isfinite(self.timeline.frame_rate) or self.timeline.frame_rate <= 0:
            raise ValueError("Timeline frame rate must be finite and positive.")
        if (isinstance(self.timeline.frame_rate_num, bool) or not isinstance(self.timeline.frame_rate_num, int)
                or isinstance(self.timeline.frame_rate_den, bool) or not isinstance(self.timeline.frame_rate_den, int)
                or self.timeline.frame_rate_num <= 0 or self.timeline.frame_rate_den <= 0):
            raise ValueError("Timeline frame-rate ratio must contain positive integers.")
        if not math.isclose(self.timeline.frame_rate, self.timeline.frame_rate_num / self.timeline.frame_rate_den, rel_tol=1e-9):
            raise ValueError("Timeline frame rate does not match its rational representation.")
        track_ids: set[str] = set()
        clip_ids: set[str] = set()
        for track in self.timeline.tracks:
            if not isinstance(track, TimelineTrack):
                raise ValueError("Timeline tracks must contain valid track objects.")
            if not isinstance(track.id, str) or not track.id.strip() or track.id in track_ids:
                raise ValueError("Track ids must be non-empty and unique strings.")
            if not isinstance(track.name, str):
                raise ValueError("Track names must be strings.")
            if track.kind not in ("video", "audio", "text"):
                raise ValueError(f"Unsupported track kind: {track.kind}")
            if not isinstance(track.muted, bool) or not isinstance(track.locked, bool):
                raise ValueError("Track muted and locked states must be booleans.")
            if isinstance(track.gain, bool) or not isinstance(track.gain, (int, float)) or not 0 <= track.gain <= 2:
                raise ValueError("Track gain must be between 0 and 2.")
            if not isinstance(track.clips, list):
                raise ValueError("Track clips must be a list.")
            track_ids.add(track.id)
            for clip in track.clips:
                if not isinstance(clip, TimelineClip):
                    raise ValueError("Track clips must contain valid clip objects.")
                clip.validate()
                if clip.track_id != track.id or clip.kind != track.kind:
                    raise ValueError("Clip is assigned to an incompatible track.")
                if clip.id in clip_ids:
                    raise ValueError(f"Duplicate clip id: {clip.id}")
                clip_ids.add(clip.id)
        if not isinstance(self.media_paths, list) or any(
            not isinstance(path, str) or not path.strip() for path in self.media_paths
        ):
            raise ValueError("Media paths must be a list of non-empty strings.")
        if not isinstance(self.export_settings, dict):
            raise ValueError("Export settings must be an object.")
        try:
            json.dumps(self.export_settings, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Export settings must contain JSON-safe values.") from exc

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "format": PROJECT_FORMAT,
            "version": PROJECT_VERSION,
            "title": self.title,
            "timeline": {
                "frame_rate": self.timeline.frame_rate,
                "frame_rate_num": self.timeline.frame_rate_num,
                "frame_rate_den": self.timeline.frame_rate_den,
                "tracks": [
                    {
                        "id": track.id,
                        "kind": track.kind,
                        "name": track.name,
                        "muted": track.muted,
                        "locked": track.locked,
                        "gain": track.gain,
                        "clips": [
                            {
                                "id": clip.id,
                                "source": clip.source,
                                "source_in": clip.source_in,
                                "source_out": clip.source_out,
                                "timeline_start": clip.timeline_start,
                                "track_id": clip.track_id,
                                "kind": clip.kind,
                                "label": clip.label,
                            }
                            for clip in track.clips
                        ],
                    }
                    for track in self.timeline.tracks
                ],
            },
            "media_paths": list(self.media_paths),
            "export_settings": self.export_settings,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "ClipForgeProject":
        if not isinstance(data, dict):
            raise ValueError("Project document must be a JSON object.")
        if data.get("format") != PROJECT_FORMAT:
            raise ValueError("This file is not a ClipForge project.")
        version = data.get("version")
        if version != PROJECT_VERSION:
            raise ValueError(f"Unsupported project version: {version!r}")
        timeline_data = data.get("timeline")
        if not isinstance(timeline_data, dict):
            raise ValueError("Project timeline is missing or invalid.")
        # Validate the legacy float before Timeline.__post_init__ derives it
        # from the rational pair. Otherwise a contradictory v1 document could
        # silently load with the numerator/denominator winning.
        raw_rate = timeline_data.get("frame_rate", 30.0)
        raw_num = timeline_data.get("frame_rate_num")
        raw_den = timeline_data.get("frame_rate_den", 1)
        if isinstance(raw_rate, bool) or not isinstance(raw_rate, (int, float)) or not math.isfinite(raw_rate) or raw_rate <= 0:
            raise ValueError("Timeline frame rate must be finite, numeric and positive.")
        if raw_num is not None:
            if (isinstance(raw_num, bool) or not isinstance(raw_num, int) or raw_num <= 0
                    or isinstance(raw_den, bool) or not isinstance(raw_den, int) or raw_den <= 0):
                raise ValueError("Timeline frame-rate ratio must contain positive integers.")
            if not math.isclose(float(raw_rate), raw_num / raw_den, rel_tol=1e-9):
                raise ValueError("Timeline frame rate does not match its rational representation.")
        timeline = Timeline(frame_rate=raw_rate, frame_rate_num=raw_num, frame_rate_den=raw_den)
        tracks = timeline_data.get("tracks", [])
        if not isinstance(tracks, list):
            raise ValueError("Timeline tracks must be a list.")
        for track_data in tracks:
            if not isinstance(track_data, dict):
                raise ValueError("Track entries must be objects.")
            if not isinstance(track_data.get("muted", False), bool) or not isinstance(track_data.get("locked", False), bool):
                raise ValueError("Track muted and locked values must be booleans.")
            gain = track_data.get("gain", 1.0)
            if isinstance(gain, bool) or not isinstance(gain, (int, float)) or not 0 <= gain <= 2:
                raise ValueError("Track gain must be between 0 and 2.")
            track = TimelineTrack(
                id=track_data.get("id", ""),
                kind=track_data.get("kind", "video"),
                name=track_data.get("name", ""),
                muted=track_data.get("muted", False),
                locked=False,
                gain=float(gain),
            )
            clips = track_data.get("clips", [])
            if not isinstance(clips, list):
                raise ValueError("Track clips must be a list.")
            for clip_data in clips:
                if not isinstance(clip_data, dict):
                    raise ValueError("Clip entries must be objects.")
                try:
                    track.add(TimelineClip(**clip_data))
                except (TypeError, AttributeError) as exc:
                    raise ValueError(f"Invalid clip entry: {exc}") from exc
            track.locked = track_data.get("locked", False)
            timeline.add_track(track)
        media_paths = data.get("media_paths", [])
        export_settings = data.get("export_settings", {})
        if not isinstance(media_paths, list) or not isinstance(export_settings, dict):
            raise ValueError("Media paths must be a list and export settings must be an object.")
        project = cls(
            title=data.get("title", "Untitled project"),
            timeline=timeline,
            media_paths=media_paths,
            export_settings=export_settings,
        )
        project.validate()
        return project

    def save(self, path: str | os.PathLike[str]) -> Path:
        destination = Path(path).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", newline="\n", dir=destination.parent,
                prefix=f".{destination.name}.", suffix=".tmp", delete=False,
            ) as handle:
                temp_name = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, destination)
        except Exception:
            if temp_name:
                try:
                    os.unlink(temp_name)
                except FileNotFoundError:
                    pass
            raise
        return destination

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> "ClipForgeProject":
        source = Path(path).expanduser()
        with source.open("r", encoding="utf-8") as handle:
            data = json.load(handle, parse_constant=_reject_json_constant)
        return cls.from_dict(data)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON numeric constant: {value}")
