## v0.5.2 — Bugfix, Slim & Performance Pass

Reliability and performance maintenance release.

# ClipForge project status

## Current build

Version: 0.5.2 (Bugfix, Slim & Performance Pass)

## Implemented

- Local Faster-Whisper transcription and transcript export.
- Transcript-window candidate generation, heuristic ranking, and overlap suppression.
- Word-aligned subtitle chunks using Whisper word timestamps, with a segment-level fallback.
- Vertical FFmpeg export at 720p or 1080p, optional burned-in subtitles, and CSV clip report.
- Tkinter desktop workflow with presets, source metadata, activity log, output-folder access, clip gallery, preview launch, and New/Open/Save/Save As project controls.
- Process-tree isolation and cancellation handling for the engine and FFmpeg descendants.
- CPU microbenchmark for candidate-selection logic.
- Actionable first-run setup guide with live Python, Tkinter, FFmpeg, FFprobe, Faster-Whisper, optional NVIDIA, and export-folder readiness checks.
- Copyable dependency installation command and direct FFmpeg download guidance; onboarding remains repeatable from Help.
- Asynchronous FFprobe metadata inspection, stale-result protection, bounded activity log, and batched UI event handling.
- Bounded undo/redo history for timeline operations, with rollback on failed edits.
- Rational frame-rate snapping and project persistence, including 30000/1001.
- FFmpeg-backed abrupt scene-change detection as an initial visual-analysis signal.

## v0.4.10 reliability update

- FFmpeg subtitle burn-in stages SRT files under a neutral temporary filename, avoiding filtergraph parsing failures for punctuation-heavy user paths; the temporary file is removed after rendering.
- H.264 output explicitly uses `yuv420p` and `+faststart`.
- CLI aspect-ratio dimensions are derived when `--width`/`--height` are omitted; explicit overrides are preserved.
- Unicode-aware prompt matching supports non-English scripts and accented Latin words.
- Oversized word-timed transcript segments split into bounded chunks; unaligned oversized segments are still skipped rather than fabricating timing.
- SRT cues are clamped to avoid overlap; FFprobe handles 90/270-degree rotation and degrades to size-only metadata on timeout/OS errors.
- Process termination runs asynchronously from Tk; project loading validates settings before mutating the interface, Save As only commits project identity after a successful write, and New Project resets the full recipe.
- GUI content can scroll on shorter/high-DPI screens; modal grabs suppress global shortcuts. The model list now includes `large-v3` and `distil-small.en`.

## v0.4.11 feature update

- `.clipforge` v1 loading rejects disagreement between its float frame rate and rational numerator/denominator before constructing the timeline.
- Scene detection timeout failures identify the timeout and media filename.
- Onboarding is adaptive and scrollable, with Continue / Choose a video pinned in the dialog footer.
- ASS caption sidecars provide four styles and per-word karaoke timing from Whisper word timestamps; SRT sidecars are still written.
- Transcript JSON can be reused with `--reuse-cached-transcript` or `--transcript PATH` to skip Whisper for subsequent prompt/duration/format changes.
- Whisper and FFmpeg report stage progress; the desktop progress bar displays determinate stage progress and a rough ETA.
- Clip gallery reads `clip_report.csv` for score, duration, explanation and excerpt; selected SRT can be opened.
- Optional audio normalization (`loudnorm`, -14 LUFS), blur-fill framing, and auto-detected NVENC/QSV/AMF encoding with libx264 fallback are available.
- Heavy CV/ML dependencies remain optional; these additions use the standard library and FFmpeg.

## Verification

- Tests: 104/104 passed under Xvfb (no-display run: 95 passed, 9 GUI tests skipped as expected), including real synthetic FFmpeg export with special-character subtitle paths, ASS karaoke and rounded-box rendering, blur-fill, loudnorm, and yuv444p-to-yuv420p output.
- Python compilation: passed.
- CLI help: passed.
- GUI startup, onboarding re-open, asynchronous readiness display, and install-command clipboard smoke tests under Xvfb: passed.
- Candidate-selection benchmark (Python 3.13.5/Linux; median across repeated runs): 250 segments 0.0068s; 1,000 segments 0.0312s; 2,500 segments 0.0837s. The v0.4.10 baseline measured 0.0073s / 0.0302s / 0.0845s in the same environment; differences are within ordinary benchmark variance, with no material regression.
- Windows visual rendering, real NVIDIA CUDA execution, and full real-media Whisper workflow remain unverified.

## Known limitations

- Moment scoring is a transparent heuristic, not a trained virality predictor or semantic video understanding model.
- Speaker diarization, face-aware reframing, and semantic multimodal scene understanding are not implemented.
- Center-crop and blur-fill are available; subject-aware tracking is not implemented.
- Whisper inference and FFmpeg export performance must be measured on the target Windows machine with representative media.


## Product direction

The product direction is now a creator-grade, multimodal AI video editing studio. Current hardware is not a design ceiling: implement optional GPU acceleration and modern model backends while preserving a CPU fallback. See [ROADMAP.md](ROADMAP.md) for architecture, milestones, research candidates, and release gates.

## v0.4.1 intelligence foundation

- Implemented feature-based candidate scoring with transcript signal, narrative completeness, explanatory structure, and optional prompt relevance.
- Added prompt-guided filtering in both CLI and desktop GUI.
- Added per-feature evidence to CSV reports.
- Current prompt matching is lexical token overlap. It does not yet understand paraphrases, video imagery, emotion, or audio events.
- Next: evaluate semantic embeddings and scene/audio analyzers behind optional interfaces; build a licensed evaluation corpus before claiming quality improvements.

## v0.4.2 validation update
- Prompt matching is a ranking signal, not a hard filter. This better matches the UI promise to prioritize topics while preserving useful fallback clips.
- GUI exposes CPU/CUDA selection; CUDA uses float16 and requires a compatible NVIDIA/CUDA environment. CPU remains the default.
- Validation on Python 3.13.5/Linux: 23/23 unit tests pass, compileall passes, CLI help passes, and a synthetic FFmpeg export with burned SRT captions produced a 5-second 720x1280 MP4 verified by ffprobe.
- Candidate-selection benchmark (median of five): 250 segments 0.0065s; 1,000 segments 0.0315s; 2,500 segments 0.0822s. These figures exclude transcription and encoding.
- Windows GUI rendering and CUDA execution still require verification on a Windows machine with compatible NVIDIA drivers.


## v0.4.3 update
- Hybrid compute mode uses CUDA/FP16 when it works and falls back to CPU/INT8, including lazy transcription decode failures. It does not split one inference across CPU and GPU.
- GUI now offers 9:16, 16:9, 1:1 and 4:5 export layouts.
- Validation: 25 unit tests pass; 60-second synthetic input generated four 15-second outputs in all four ratios, with audio and ffprobe dimensions/duration verified.
- Still not verified: Windows GUI rendering, real-world CUDA execution, and end-to-end Whisper inference on a user's machine.


## v0.4.4 progress
- Desktop keyboard shortcuts and File/Edit/Help menus are implemented.
- A UI-independent timeline model is implemented and tested.
- A visible timeline, preview synchronization, undo/redo and project persistence remain future work.


## v0.4.5 project persistence (superseded by v0.4.6)

- Added `clipforge.project.ClipForgeProject` with a versioned JSON document format (`.clipforge`).
- Timeline tracks, clips, lock/mute states, media paths, and export settings round-trip through save/load.
- Saves use a same-directory temporary file, flush/fsync, and atomic replacement.
- Project loading rejects unsupported formats/versions, invalid timing, duplicate IDs, incompatible clip/track assignments, and non-JSON settings.
- Project lifecycle controls are now available in the desktop File menu. The current UI saves source and generation settings; timeline editing remains model-level until the visual editor is built.

## Current verification (development environment)

- Unit tests: 44 passing.
- Python compilation: passed.
- CLI help: passed.
- PySide6 evaluation: not completed because package installation was blocked by unavailable network/DNS in this environment. The current Tkinter app remains intact; do not assume a Qt migration has happened.
- Windows visual testing, real NVIDIA CUDA execution, and full real-media Whisper workflow remain unverified here.


## v0.4.6 project workflow and timeline editing

- File menu supports New, Open, Save and Save As for `.clipforge` projects.
- Saved workflow state includes source media, output path, model/device, preset, export ratio/resolution, clip count/durations, prompt and caption toggle.
- Timeline model supports move, trim and split operations; split preserves the original source-time mapping.
- Validation now rejects malformed identifiers, track metadata and non-boolean track state.
- Verification: 44/44 unit tests, compileall, CLI help, Xvfb GUI startup and project save/load smoke test passed.
- Candidate-selection benchmark: 250 segments 0.0069s; 1,000 segments 0.0295s; 2,500 segments 0.0801s (median of five; excludes transcription and encoding).


## v0.4.7

The desktop app now includes a first-run guide, asynchronous source metadata inspection, bounded activity logging, and batched UI event processing. Project validation has additional malformed-state checks. The interface remains Tkinter-based pending a verified GUI framework migration.


## v0.4.8 verification notes

- A generated two-shot MP4 was analyzed by the real FFmpeg scene detector; the cut at 1.0 seconds was detected.
- A synthetic 5-second video with audio was exported to a 2-second 720x1280 clip and verified with FFprobe for duration, dimensions, and audio stream.
- The scene detector is not yet connected to candidate ranking or the desktop UI. It detects abrupt shot changes, not semantic meaning.
- Exact rational frame-rate values survive project serialization and timeline snapping.
- PySide6 is not installed in this environment; package installation failed because the package index could not be resolved. The existing Tkinter application remains unchanged apart from its version title.
- No real NVIDIA GPU or full Faster-Whisper media run was available in this sandbox.


## v0.4.9 onboarding update

- Readiness checks run in a worker thread and report required dependencies separately from optional GPU support.
- CPU processing remains available when NVIDIA tooling is absent.
- The onboarding preference is only saved when the user explicitly checks the opt-out box.
- Install command copying is a convenience; the app does not silently install packages or modify the user's Python environment.

- Synthetic integration: a generated two-scene, four-second MP4 produced a detected cut at 2.0 seconds; a three-second vertical export was verified at 360×640 with AAC audio.
- Coverage run under Xvfb: 61% aggregate statement coverage across app and core modules; GUI event/error paths and the full Whisper pipeline still need broader integration coverage.
- PySide6 and Ruff installation were attempted but package-index DNS was unavailable. Pytest, Coverage, Xvfb, FFmpeg and FFprobe were available and used.

## v0.5.0-alpha2 update

Editor milestone: real FFmpeg-backed preview frames, debounced scrubbing, play/pause and frame-step controls, worker-thread thumbnail/waveform extraction, edge trim editing, and `.clipforge` v1 project save/load integration. Optional dependency discovery is isolated in `clipforge/optional_media.py`; missing packages do not prevent core startup.


## v0.5.0-alpha3 update

Alpha3 adds a persistent FFmpeg raw-RGB playback reader with a bounded three-frame buffer, monotonic playhead timing, optional ffplay audio, seek restart, and process teardown. Smart face framing samples up to five frames, smooths normalized face centers, and builds a bounded dynamic crop expression; missing OpenCV or no detected face falls back to center crop. Candidate ranking accepts the opt-in `--semantic-model` flag and blends semantic similarity with Unicode lexical relevance only when sentence-transformers is installed and the requested model is locally available.

The editor supports audio-only WAV/MP3/M4A imports, waveform lanes, and multi-frame thumbnail strips. Export reports now preserve source path, source range, output dimensions and framing. The clip gallery includes a caption editor that writes an SRT sidecar and re-renders only the selected clip through `reexport_single_clip`, without invoking Whisper. `.clipforge` v1 remains unchanged.


## v0.5.0-beta1 update

Multi-clip timeline sequencing and timed SRT transcript editing are now available. Playback transitions between timeline-ordered video clips without per-frame process spawning; single-clip re-export accepts individual caption cues and retains their relative timings. Word-level aligned edit/retime helpers are available in `clipforge.transcript`.


## v0.5.0-beta2 update

Timeline export is available from the Editor Export control. Video clips are composited at timeline positions; audio clips are mixed with delay and limiting; consecutive gapless clips support xfade/acrossfade. Track mute/gain are persisted with backward-compatible defaults. Caption sidecar cues appear as purple pills on the timeline.


## v0.5.0-beta4 development update

The Editor's Smart face framing toggle now reaches timeline export and reuses the established optional face-sampling/crop-trajectory implementation. Caption preset labels created by Auto-Clip are resolved into distinct Clean, Bold Pop, Minimal Box, and Creator subtitle styles during timeline export. OpenCV remains optional; failed or unavailable detection falls back to center crop.

## v0.5.0-beta5 — Export Queue & Workflow Reliability

- Added a serial background export queue. Every queued job receives a deep timeline snapshot, so editing the open project cannot alter an export already in progress.
- Added explicit queued/running/completed/failed/cancelled states and queued-job cancellation.
- Queued FFmpeg renders use a cancellable process path; cancellation terminates FFmpeg and removes an incomplete output file.
- The Editor now launches exports in the background and displays a compact status dialog instead of blocking the Tk event loop.
- Existing synchronous `render_timeline()` callers remain compatible.
- Verification: 152/152 tests pass under Xvfb; headless run passes with 13 expected GUI skips; compileall clean.


## v0.5.0-beta6 — Autosave & Export Profiles

- Atomic 60-second autosave and close-time recovery snapshots, with startup restore prompt.
- Local validated export profiles for Shorts, Reels, TikTok, landscape and square formats.
- Added autosave/recovery and export-profile regression tests.

## v0.5.1 real-world shakedown checklist

Run `python tools/shakedown_check.py path/to/video.mp4 --preset shorts` before reporting a real-footage issue. Validate these five source classes on Windows and record results:

1. 45–90 minute 1080p podcast / talking-head recording.
2. 9:16 variable-frame-rate / 90°-rotated phone video.
3. `yuv444p` / OBS MKV screen recording or gaming capture.
4. Two-speaker / noisy audio with laughter or music.
5. Non-English / accented speech (Hindi, Hinglish, or Spanish).

Record Whisper model/device, export preset, A/V duration delta, output codecs/pixel format, and any fallback messages. Synthetic tests do not replace this real-footage pass.

## v0.5.1 reliability release notes

This release is a hardening-only increment. It does not add creator-facing editing features or change the `.clipforge` v1 schema. Export queue state transitions are synchronized; cancellation terminates FFmpeg process groups and removes partial outputs; hardware encoder auto-selection uses an actual synthetic encode probe and falls back to `libx264`. Whisper timestamps are finite, monotonic and source-bounded. Waveform extraction uses 200 Hz mono PCM with a 16 MiB guard, and editor thumbnail entries are capped. Font selection resolves an installed cross-platform sans font where available.

### Five-video Windows shakedown

1. 45–90 min 1080p podcast / talking-head.
2. 9:16 VFR / 90°-rotated phone video.
3. `yuv444p` / OBS MKV screen recording or gaming capture.
4. Two-speaker / noisy audio with laughter or music.
5. Non-English / accented speech (Hindi, Hinglish, or Spanish).

Run `python tools/shakedown_check.py <video> --preset shorts` for a local export and ffprobe validation. The synthetic CI-style sample passed in the development environment; this is not a substitute for the five real Windows sources.
