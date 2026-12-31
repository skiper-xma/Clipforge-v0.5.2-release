"""Caption-sidecar editing and single-clip re-export without Whisper inference."""
from __future__ import annotations

from pathlib import Path

from .captions import write_ass
from .engine import Candidate, SpeechSegment, require_ffmpeg, run_ffmpeg, write_srt
from .transcript import write_srt_cues


def reexport_single_clip(source: str | Path, start: float, end: float, output: str | Path,
                         caption_text: str, *, caption_format: str = "srt",
                         caption_preset: str = "Clean", width: int = 1080,
                         height: int = 1920, framing: str = "center-crop",
                         burn_captions: bool = True, encoder: str = "auto",
                         caption_cues: list[SpeechSegment] | None = None) -> Path:
    """Write an editable caption sidecar and render exactly one clip.

    This deliberately accepts the edited caption text directly. It never calls
    Faster-Whisper or transcribes the source video again.
    """
    source_path, output_path = Path(source), Path(output)
    if end <= start:
        raise ValueError("Clip end must be after clip start")
    if caption_format not in {"srt", "ass"}:
        raise ValueError("Caption format must be 'srt' or 'ass'")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar = output_path.with_suffix("." + caption_format)
    segment = SpeechSegment(float(start), float(end), caption_text.strip())
    cues = list(caption_cues) if caption_cues is not None else [segment]
    if caption_format == "srt":
        if caption_cues is not None:
            write_srt_cues(cues, start, end, sidecar)
        else:
            write_srt(cues, start, end, sidecar)
    else:
        write_ass(cues, start, end, sidecar, preset=caption_preset,
                  width=width, height=height)
    candidate = Candidate(float(start), float(end), 0.0, caption_text.strip(), "Edited caption")
    run_ffmpeg(require_ffmpeg(), source_path, candidate, output_path, width, height,
               sidecar if burn_captions and any(c.text.strip() for c in cues) else None,
               framing=framing, encoder=encoder)
    return output_path
