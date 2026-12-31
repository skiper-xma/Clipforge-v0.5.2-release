"""FFmpeg renderer for ClipForge's editable multi-track timeline."""
from __future__ import annotations

import subprocess
import tempfile

from .transcript import parse_srt, format_timestamp
from pathlib import Path
from typing import Any

from .engine import require_ffmpeg


def render_timeline(timeline: Any, output: str | Path, *, width: int = 1080,
                    height: int = 1920, transition: str = "cut",
                    fade_duration: float = 0.35, normalize_audio: bool = False,
                    encoder: str = "auto", burn_captions: bool = True,
                    smart_reframe: bool = False, timeout: float | None = None,
                    cancel_event: Any = None) -> Path:
    """Render video clips in timeline order and mix audio clips at timeline offsets.

    Gaps are preserved as black video. Audio clips may overlap and are mixed with
    per-clip delay/gain; muted tracks are omitted. Crossfade applies to adjacent,
    gapless video clips and is rejected when a source is too short.
    """
    if transition not in {"cut", "crossfade"}:
        raise ValueError("transition must be 'cut' or 'crossfade'")
    if fade_duration <= 0 or fade_duration > 2:
        raise ValueError("fade_duration must be between 0 and 2 seconds")
    videos = sorted((c for t in timeline.tracks if t.kind == "video" for c in t.clips),
                    key=lambda c: (c.timeline_start, c.id))
    audios = [(t, c) for t in timeline.tracks if t.kind == "audio" and not t.muted for c in t.clips]
    if not videos:
        raise ValueError("Timeline contains no video clips")
    if transition == "crossfade":
        for a, b in zip(videos, videos[1:]):
            if abs(a.timeline_end - b.timeline_start) < 1e-3 and min(a.duration, b.duration) <= fade_duration:
                raise ValueError("Crossfade duration must be shorter than both adjacent clips")
    if encoder not in {"auto", "libx264", "h264_nvenc", "h264_qsv", "h264_amf"}:
        raise ValueError("Unsupported H.264 encoder selection")
    ffmpeg = require_ffmpeg()
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    all_clips = videos + [c for _, c in audios]
    inputs: list[str] = []
    for clip in all_clips:
        source = Path(clip.source)
        if not source.is_file():
            raise FileNotFoundError(source)
        inputs += ["-i", str(source)]
    filters: list[str] = []
    audio_labels: list[str] = []

    def video_chain(clip: Any, input_index: int, label: str) -> str:
        base = (f"[{input_index}:v]trim=start={clip.source_in:.6f}:duration={clip.duration:.6f},"
                "setpts=PTS-STARTPTS,")
        if smart_reframe:
            try:
                from .engine import Candidate, _smart_face_filter
                framing = _smart_face_filter(Path(clip.source),
                    Candidate(clip.source_in, clip.source_out, 0.0, ""), width, height)
            except Exception:
                framing = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        else:
            framing = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        return base + framing + f",fps={timeline.frame_rate}[{label}]"
    duration = max(float(timeline.duration), max(c.timeline_end for c in videos))
    if transition == "crossfade" and len(videos) > 1:
        if any(abs(a.timeline_end - b.timeline_start) >= 1e-3 for a, b in zip(videos, videos[1:])):
            raise ValueError("Crossfade currently requires consecutive gapless video clips")
        for index, clip in enumerate(videos):
            filters.append(video_chain(clip, index, f"v{index}"))
        previous = "v0"
        elapsed = videos[0].duration
        for index in range(1, len(videos)):
            out = f"vx{index}"
            offset = elapsed - fade_duration
            filters.append(f"[{previous}][v{index}]xfade=transition=fade:duration={fade_duration:.4f}:offset={offset:.6f}[{out}]")
            previous = out
            elapsed += videos[index].duration - fade_duration
        filters.append(f"[{previous}]format=yuv420p[vbase]")
        duration = elapsed
    else:
        # Composite clips at their actual timeline positions over a black canvas.
        filters.append(f"color=c=black:s={width}x{height}:r={timeline.frame_rate}:d={duration:.6f}[base0]")
        base = "base0"
        for index, clip in enumerate(videos):
            label = f"v{index}"
            filters.append(video_chain(clip, index, label))
            next_base = f"base{index+1}"
            filters.append(f"[{base}][{label}]overlay=eof_action=pass:enable='between(t,{clip.timeline_start:.6f},{clip.timeline_end:.6f})'[{next_base}]")
            base = next_base
        filters.append(f"[{base}]format=yuv420p[vbase]")
    caption_groups: dict[str, list[tuple[float, float, str]]] = {}
    caption_temps: list[str] = []
    if burn_captions:
        caption_sources = [(Path(clip.source).with_suffix(".srt"), clip.source_in, clip.source_out,
                            clip.timeline_start, "Clean") for clip in videos]
        caption_sources.extend((Path(clip.source), clip.source_in, clip.source_out, clip.timeline_start,
                                next((name for name in ("Bold Pop", "Minimal Box", "Creator", "Clean")
                                      if name.lower() in clip.label.lower()), "Clean"))
                               for track in timeline.tracks if track.kind == "text" for clip in track.clips
                               if Path(clip.source).suffix.lower() == ".srt")
        for subtitle_path, source_in, source_out, timeline_start, preset in caption_sources:
            if not subtitle_path.is_file():
                continue
            try:
                for cue in parse_srt(subtitle_path.read_text(encoding="utf-8")):
                    start = max(cue.start, source_in)
                    end = min(cue.end, source_out)
                    if end > start:
                        caption_groups.setdefault(preset, []).append((timeline_start + start-source_in,
                                                                       timeline_start + end-source_in, cue.text))
            except (OSError, ValueError):
                continue
    preset_styles = {
        "Clean": "FontName=Arial,FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BorderStyle=1,Outline=2,Shadow=1,Bold=1",
        "Bold Pop": "FontName=Arial,FontSize=21,PrimaryColour=&H0000FFFF,SecondaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=4,Shadow=2,Bold=1",
        "Minimal Box": "FontName=Arial,FontSize=17,PrimaryColour=&H00FFFFFF,BackColour=&H99000000,BorderStyle=3,Outline=10,Shadow=0,Bold=0",
        "Creator": "FontName=Arial,FontSize=19,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=2,Bold=1",
    }
    current_video = "vbase"
    for group_index, (preset, entries) in enumerate(caption_groups.items()):
        entries.sort(key=lambda item: item[0])
        handle = tempfile.NamedTemporaryFile("w", suffix=".srt", encoding="utf-8", delete=False)
        caption_temps.append(handle.name)
        try:
            for index, (start, end, text) in enumerate(entries, 1):
                handle.write(f"{index}\n{format_timestamp(start)} --> {format_timestamp(end)}\n{text}\n\n")
        finally:
            handle.close()
        escaped = handle.name.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        next_video = f"vsub{group_index}"
        style = preset_styles.get(preset, preset_styles["Clean"])
        filters.append(f"[{current_video}]subtitles=filename='{escaped}':force_style='{style}'[{next_video}]")
        current_video = next_video
    if current_video != "vbase":
        filters.append(f"[{current_video}]null[vout]")
    else:
        filters.append("[vbase]null[vout]")
    audio_offset = len(videos)
    crossfade_audio = transition == "crossfade" and len(audios) > 1 and all(
        abs(a[1].timeline_end - b[1].timeline_start) < 1e-3 for a, b in zip(audios, audios[1:]))
    for index, (track, clip) in enumerate(audios):
        source_index = audio_offset + index
        label = f"a{index}"
        gain = float(getattr(clip, "gain", 1.0))
        gain = max(0.0, min(2.0, gain * float(getattr(track, "gain", 1.0))))
        delay_ms = 0 if crossfade_audio else max(0, round(clip.timeline_start * 1000))
        filters.append(f"[{source_index}:a]atrim=start={clip.source_in}:duration={clip.duration},asetpts=PTS-STARTPTS,volume={gain:.4f},adelay={delay_ms}|{delay_ms}[{label}]")
        audio_labels.append(f"[{label}]")
    audio_map = ""
    if audio_labels:
        if crossfade_audio:
            previous = "a0"
            for index in range(1, len(audio_labels)):
                out = f"ax{index}"
                fade = min(fade_duration, audios[index-1][1].duration / 2, audios[index][1].duration / 2)
                if fade <= 0:
                    raise ValueError("Audio clips are too short for crossfade")
                filters.append(f"[{previous}][a{index}]acrossfade=d={fade:.4f}:c1=tri:c2=tri[{out}]")
                previous = out
            filters.append(f"[{previous}]alimiter=limit=0.95[aout]")
        else:
            filters.append("".join(audio_labels) + f"amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]")
        if normalize_audio:
            filters.append("[aout]loudnorm=I=-14:TP=-1.5:LRA=11[aoutnorm]")
            audio_map = "[aoutnorm]"
        else:
            audio_map = "[aout]"
    args = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *inputs,
            "-filter_complex", ";".join(filters), "-map", "[vout]"]
    if audio_map:
        args += ["-map", audio_map]
    else:
        args += ["-an"]
    if encoder == "auto":
        from .diagnostics import probe_h264_encoder
        probe = probe_h264_encoder(ffmpeg)
        selected_encoder = probe.detail.split(" ", 1)[0] if probe.status == "ready" else "libx264"
        if selected_encoder not in {"libx264", "h264_nvenc", "h264_qsv", "h264_amf"}:
            selected_encoder = "libx264"
        if selected_encoder == "libx264":
            print("Hardware H.264 encoder probe unavailable; using libx264 CPU fallback.")
    else:
        selected_encoder = encoder
    args += ["-c:v", selected_encoder]
    if selected_encoder == "libx264":
        args += ["-preset", "veryfast"]
    args += ["-pix_fmt", "yuv420p"]
    if audio_map:
        args += ["-c:a", "aac", "-b:a", "192k"]
    args += ["-movflags", "+faststart", "-t", f"{duration:.6f}", str(target)]
    try:
        if cancel_event is None:
            subprocess.run(args, check=True, timeout=timeout, capture_output=True, text=True)
        else:
            # Popen is used only for queued exports so cancellation can terminate
            # FFmpeg without changing the established synchronous API.
            from .processes import process_group_options, terminate_process_tree
            process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                       **process_group_options())
            started = __import__("time").monotonic()
            while process.poll() is None:
                if cancel_event.is_set():
                    terminate_process_tree(process, timeout=2.0)
                    target.unlink(missing_ok=True)
                    raise RuntimeError("Export cancelled")
                if timeout is not None and __import__("time").monotonic() - started > timeout:
                    terminate_process_tree(process, timeout=2.0)
                    target.unlink(missing_ok=True)
                    raise subprocess.TimeoutExpired(args, timeout)
                cancel_event.wait(0.1)
            stderr = process.stderr.read() if process.stderr else ""
            if process.returncode:
                target.unlink(missing_ok=True)
                raise subprocess.CalledProcessError(process.returncode, args, stderr=stderr)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        for caption_temp in caption_temps:
            Path(caption_temp).unlink(missing_ok=True)
    return target
