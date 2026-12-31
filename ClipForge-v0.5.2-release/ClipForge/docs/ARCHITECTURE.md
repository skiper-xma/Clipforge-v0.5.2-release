# ClipForge backend architecture

ClipForge is local-first. UI modules are adapters, not owners of media-processing state.

## Core
- `engine.py`: `WordTiming`, `SpeechSegment`, `Candidate`, `transcribe`, `score_text`, `analyze_candidate`, `make_candidates`, `load_transcript`, `save_transcript`, `transcript_matches_source`.
- `transcript.py`: `parse_timestamp`, `format_timestamp`, `parse_srt`, `write_srt_cues`, `edit_word`, `retime_word`.
- `timeline.py`: `Timeline`, `TimelineTrack`, `TimelineClip`, `TimelineHistory` and their add/remove/undo/redo contracts.
- `captions.py`: `ASS_PRESETS`, `resolve_caption_font`, `ellipsize_caption`, `write_ass`.
- `project.py`: `ClipForgeProject` and `.clipforge` v1 serialization. The v1 schema is a compatibility boundary.
- `autosave.py`: `AutoSaveManager`, recovery-path and atomic snapshot contracts.

## Rendering
- `timeline_render.py`: `render_timeline(timeline, output, **options)` owns FFmpeg filtergraph construction and output validation.
- `reexport.py`: single-clip render adapter.
- `export_presets.py`: immutable `ExportPreset`, `PRESETS`, `get_preset`.
- `export_queue.py`: `ExportQueue.submit`, `snapshot`, `cancel`, `close`; renderer callback contract accepts a timeline snapshot, output path, and `cancel_event`.
- `processes.py`: cross-platform process-group lifecycle helpers.

## Presentation
- `editor.py` and `ui_widgets.py` currently implement Tkinter presentation, input handling and polling. They should call Core/Rendering APIs and marshal results onto the UI thread. They must not own transcription algorithms, filtergraph construction, project schema rules or subprocess lifetime policy.
- A future PySide6 presentation layer should consume the same framework-neutral contracts below. It should receive immutable result objects/events and never import Tkinter modules.

## AI adapters
- Whisper is optional through `faster-whisper` in `engine.py`.
- VAD is optional and must retain deterministic fallback behavior.
- Semantic ranking is optional through `semantic.py`.
- Scene and face detection are optional adapters in `scenes.py` and `reframing.py`; OpenCV/MediaPipe must never be mandatory.
- `optional_media.py` provides optional frame/waveform helpers and bounded thumbnail cache primitives.

## UI-framework-agnostic contracts (must remain stable)
1. `WordTiming(start, end, word)`, `SpeechSegment(start, end, text, words)`, and `Candidate(start, end, score, text, reasons, features)`.
2. `transcribe(path, model_name, device, compute_type) -> list[SpeechSegment]`.
3. `score_text`, `analyze_candidate`, and `make_candidates` pure scoring/selection functions.
4. `parse_srt`, `write_srt_cues`, `edit_word`, and `retime_word`.
5. `Timeline`, `TimelineTrack`, `TimelineClip`, `TimelineHistory` data model and undo semantics.
6. `ClipForgeProject` load/save and `.clipforge` v1 serialized representation.
7. `write_ass` and `resolve_caption_font` caption-generation APIs.
8. `render_timeline(timeline, output, **options)` and `reexport_single_clip` rendering contracts.
9. `ExportQueue` job state snapshots and cancellation-event contract.
10. `AutoSaveManager` snapshot/recovery contract.

No UI framework object, widget, callback, or event loop should cross these boundaries.
