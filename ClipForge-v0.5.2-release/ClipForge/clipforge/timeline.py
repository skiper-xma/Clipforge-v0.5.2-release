"""Small, UI-independent timeline model for ClipForge's future editor.

Times are stored in seconds as floats. The model deliberately does not render
media; it provides validated edit decisions that preview and FFmpeg can share.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
from fractions import Fraction
import math
from typing import Literal

TrackKind = Literal["video", "audio", "text"]


@dataclass(frozen=True, slots=True)
class TimelineClip:
    id: str
    source: str
    source_in: float
    source_out: float
    timeline_start: float
    track_id: str
    kind: TrackKind = "video"
    label: str = ""

    @property
    def duration(self) -> float:
        return self.source_out - self.source_in

    @property
    def timeline_end(self) -> float:
        return self.timeline_start + self.duration

    def validate(self) -> None:
        if not all(isinstance(value, str) for value in (self.id, self.source, self.track_id, self.label)):
            raise ValueError("Clip identifiers, source and label must be strings.")
        if not self.id.strip() or not self.source.strip() or not self.track_id.strip():
            raise ValueError("Clip id, source and track id are required.")
        values = (self.source_in, self.source_out, self.timeline_start)
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in values):
            raise ValueError("Timeline times must be numeric.")
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Timeline times must be finite numbers.")
        if self.source_in < 0 or self.source_out <= self.source_in or self.timeline_start < 0:
            raise ValueError("Clip source range and timeline position are invalid.")
        if self.kind not in ("video", "audio", "text"):
            raise ValueError(f"Unsupported track kind: {self.kind}")


@dataclass(slots=True)
class TimelineTrack:
    id: str
    kind: TrackKind
    name: str
    clips: list[TimelineClip] = field(default_factory=list)
    muted: bool = False
    locked: bool = False
    gain: float = 1.0

    def add(self, clip: TimelineClip, *, allow_overlap: bool = True) -> None:
        clip.validate()
        if clip.track_id != self.id or clip.kind != self.kind:
            raise ValueError("Clip type and track do not match.")
        if self.locked:
            raise ValueError("Cannot edit a locked track.")
        if any(existing.id == clip.id for existing in self.clips):
            raise ValueError(f"Duplicate clip id: {clip.id}")
        if not allow_overlap and any(
            clip.timeline_start < existing.timeline_end and existing.timeline_start < clip.timeline_end
            for existing in self.clips
        ):
            raise ValueError("Clip overlaps another clip on this track.")
        self.clips.append(clip)
        self.clips.sort(key=lambda item: (item.timeline_start, item.id))

    def get(self, clip_id: str) -> TimelineClip:
        for clip in self.clips:
            if clip.id == clip_id:
                return clip
        raise KeyError(clip_id)

    def replace(self, updated: TimelineClip, *, allow_overlap: bool = True) -> TimelineClip:
        """Replace a clip while preserving track invariants; return the old clip."""
        if self.locked:
            raise ValueError("Cannot edit a locked track.")
        updated.validate()
        if updated.track_id != self.id or updated.kind != self.kind:
            raise ValueError("Clip type and track do not match.")
        old = self.get(updated.id)
        others = [clip for clip in self.clips if clip.id != updated.id]
        if not allow_overlap and any(
            updated.timeline_start < item.timeline_end and item.timeline_start < updated.timeline_end
            for item in others
        ):
            raise ValueError("Clip overlaps another clip on this track.")
        self.clips.remove(old)
        self.clips.append(updated)
        self.clips.sort(key=lambda item: (item.timeline_start, item.id))
        return old

    def move(self, clip_id: str, timeline_start: float, *, allow_overlap: bool = True) -> TimelineClip:
        clip = self.get(clip_id)
        return self.replace(
            TimelineClip(clip.id, clip.source, clip.source_in, clip.source_out,
                         timeline_start, clip.track_id, clip.kind, clip.label),
            allow_overlap=allow_overlap,
        )

    def trim(self, clip_id: str, *, source_in: float | None = None,
             source_out: float | None = None, allow_overlap: bool = True) -> TimelineClip:
        clip = self.get(clip_id)
        return self.replace(
            TimelineClip(clip.id, clip.source,
                         clip.source_in if source_in is None else source_in,
                         clip.source_out if source_out is None else source_out,
                         clip.timeline_start, clip.track_id, clip.kind, clip.label),
            allow_overlap=allow_overlap,
        )

    def split(self, clip_id: str, timeline_position: float) -> tuple[TimelineClip, TimelineClip]:
        """Split at a timeline time, preserving source-time alignment."""
        clip = self.get(clip_id)
        if not math.isfinite(timeline_position) or not clip.timeline_start < timeline_position < clip.timeline_end:
            raise ValueError("Split position must be inside the clip.")
        source_split = clip.source_in + (timeline_position - clip.timeline_start)
        left = TimelineClip(clip.id, clip.source, clip.source_in, source_split,
                            clip.timeline_start, clip.track_id, clip.kind, clip.label)
        # IDs are deterministic enough for a model operation and collision checked.
        right_id = f"{clip.id}-split"
        suffix = 2
        while any(item.id == right_id for item in self.clips):
            right_id = f"{clip.id}-split-{suffix}"
            suffix += 1
        right = TimelineClip(right_id, clip.source, source_split, clip.source_out,
                             timeline_position, clip.track_id, clip.kind, clip.label)
        self.replace(left)
        self.add(right)
        return left, right

    def remove(self, clip_id: str) -> TimelineClip:
        if self.locked:
            raise ValueError("Cannot edit a locked track.")
        for index, clip in enumerate(self.clips):
            if clip.id == clip_id:
                return self.clips.pop(index)
        raise KeyError(clip_id)


@dataclass(slots=True)
class Timeline:
    frame_rate: float = 30.0
    tracks: list[TimelineTrack] = field(default_factory=list)
    frame_rate_num: int | None = None
    frame_rate_den: int = 1

    def __post_init__(self) -> None:
        if isinstance(self.frame_rate, bool) or not isinstance(self.frame_rate, (int, float)):
            raise ValueError("Frame rate must be numeric.")
        if not math.isfinite(self.frame_rate) or self.frame_rate <= 0:
            raise ValueError("Frame rate must be a finite positive number.")
        if self.frame_rate_num is None:
            inferred = Fraction(str(self.frame_rate)).limit_denominator(100_000)
            self.frame_rate_num = inferred.numerator
            self.frame_rate_den = inferred.denominator
        if (isinstance(self.frame_rate_num, bool) or not isinstance(self.frame_rate_num, int)
                or isinstance(self.frame_rate_den, bool) or not isinstance(self.frame_rate_den, int)
                or self.frame_rate_num <= 0 or self.frame_rate_den <= 0):
            raise ValueError("Frame-rate numerator and denominator must be positive integers.")
        self.frame_rate = self.frame_rate_num / self.frame_rate_den

    def set_frame_rate_ratio(self, numerator: int, denominator: int) -> None:
        """Set an exact rational frame rate, e.g. 30000/1001 for NTSC video."""
        if (isinstance(numerator, bool) or not isinstance(numerator, int)
                or isinstance(denominator, bool) or not isinstance(denominator, int)
                or numerator <= 0 or denominator <= 0):
            raise ValueError("Frame-rate numerator and denominator must be positive integers.")
        self.frame_rate_num = numerator
        self.frame_rate_den = denominator
        self.frame_rate = numerator / denominator

    @property
    def duration(self) -> float:
        return max((clip.timeline_end for track in self.tracks for clip in track.clips), default=0.0)

    def add_track(self, track: TimelineTrack) -> None:
        if not isinstance(track, TimelineTrack):
            raise ValueError("Timeline tracks must be TimelineTrack instances.")
        if not isinstance(track.id, str) or not track.id.strip():
            raise ValueError("Track id is required.")
        if not isinstance(track.kind, str) or track.kind not in ("video", "audio", "text"):
            raise ValueError(f"Unsupported track kind: {track.kind}")
        if not isinstance(track.name, str):
            raise ValueError("Track name must be a string.")
        if not isinstance(track.muted, bool) or not isinstance(track.locked, bool):
            raise ValueError("Track muted and locked states must be booleans.")
        if isinstance(track.gain, bool) or not isinstance(track.gain, (int, float)) or not math.isfinite(track.gain) or not 0 <= track.gain <= 2:
            raise ValueError("Track gain must be between 0 and 2.")
        if any(existing.id == track.id for existing in self.tracks):
            raise ValueError(f"Duplicate track id: {track.id}")
        self.tracks.append(track)

    def snap(self, seconds: float) -> float:
        if not math.isfinite(seconds):
            raise ValueError("Timeline position must be finite.")
        frames = round(seconds * self.frame_rate_num / self.frame_rate_den)
        return frames * self.frame_rate_den / self.frame_rate_num


class TimelineHistory:
    """Bounded snapshot-based undo/redo history for timeline editing.

    Actions are applied through ``perform``. A failed action is rolled back and
    never enters history. Snapshots keep this layer independent from any GUI.
    """

    def __init__(self, timeline: Timeline, *, limit: int = 100) -> None:
        if not isinstance(timeline, Timeline):
            raise TypeError("TimelineHistory requires a Timeline instance.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("History limit must be a positive integer.")
        self.timeline = timeline
        self.limit = limit
        self._undo: list[tuple[float, int, int, list[TimelineTrack]]] = []
        self._redo: list[tuple[float, int, int, list[TimelineTrack]]] = []

    def _snapshot(self) -> tuple[float, int, int, list[TimelineTrack]]:
        return (self.timeline.frame_rate, self.timeline.frame_rate_num,
                self.timeline.frame_rate_den, deepcopy(self.timeline.tracks))

    def _restore(self, snapshot: tuple[float, int, int, list[TimelineTrack]]) -> None:
        (self.timeline.frame_rate, self.timeline.frame_rate_num,
         self.timeline.frame_rate_den, self.timeline.tracks) = deepcopy(snapshot)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def perform(self, action, *args, **kwargs):
        """Apply a timeline/track method and record it if successful."""
        before = self._snapshot()
        try:
            result = action(*args, **kwargs)
        except Exception:
            self._restore(before)
            raise
        self._undo.append(before)
        if len(self._undo) > self.limit:
            del self._undo[0]
        self._redo.clear()
        return result

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        if len(self._undo) > self.limit:
            del self._undo[0]
        return True

    def _track(self, track_id: str) -> TimelineTrack:
        for track in self.timeline.tracks:
            if track.id == track_id:
                return track
        raise KeyError(track_id)

    def move(self, track_id: str, clip_id: str, timeline_start: float, *, allow_overlap: bool = True) -> TimelineClip:
        return self.perform(lambda: self._track(track_id).move(clip_id, timeline_start, allow_overlap=allow_overlap))

    def trim(self, track_id: str, clip_id: str, *, source_in: float | None = None,
             source_out: float | None = None, allow_overlap: bool = True) -> TimelineClip:
        return self.perform(lambda: self._track(track_id).trim(
            clip_id, source_in=source_in, source_out=source_out, allow_overlap=allow_overlap))

    def split(self, track_id: str, clip_id: str, timeline_position: float) -> tuple[TimelineClip, TimelineClip]:
        return self.perform(lambda: self._track(track_id).split(clip_id, timeline_position))

    def remove(self, track_id: str, clip_id: str) -> TimelineClip:
        return self.perform(lambda: self._track(track_id).remove(clip_id))

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
