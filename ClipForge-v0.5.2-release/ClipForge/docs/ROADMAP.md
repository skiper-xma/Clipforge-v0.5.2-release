## v0.5.2 — Bugfix, Slim & Performance Pass

Reliability and performance maintenance release.

# ClipForge Studio Roadmap

## Product direction

ClipForge is evolving into a creator-grade AI video repurposing and editing studio. The product should compete on output quality, editing control, explainability, and workflow speed—not merely on the number of AI features.

The project is no longer constrained to the user's current laptop. Design for modern Windows hardware with optional NVIDIA GPU acceleration, while retaining a clean CPU fallback. Do not hard-code a target GPU or assume a specific LOQ/Legion configuration until the machine is selected.

## Product principles

1. **Quality before novelty.** Every automated edit must be reviewable and correctable.
2. **Multimodal by design.** Combine transcript, audio dynamics, scene changes, visual content, and subject tracking. Transcript-only scoring is a baseline, not the final intelligence layer.
3. **Local-first, optional acceleration.** Local processing is the default product advantage. GPU acceleration and optional cloud/model providers can be added behind provider interfaces, never required for basic operation.
4. **Explainable selection.** Show why a moment was selected and expose confidence/feature evidence. Do not label heuristic scores as a real-world virality prediction without a validated model and dataset.
5. **Human-in-the-loop editing.** AI proposes; the user can preview, trim, reorder, restyle, and approve before export.
6. **Modular dependencies.** Heavy computer-vision, diarization, and multimodal models must be optional capabilities with isolated installation and clear hardware requirements.
7. **Measured releases.** Each milestone requires tests, sample-media integration checks, profiling, and a documented limitations list.

## Competitive capability target

The reference workflow includes prompt-guided moment discovery, multimodal video understanding, subject-aware reframing, animated captions, B-roll and audio polish, timeline/text-based editing, batch jobs, and export/publishing workflows.

ClipForge should build these as separate, composable systems rather than one opaque AI pass:

- **Media ingest:** ffprobe metadata, audio extraction, thumbnails, scene boundaries.
- **Speech intelligence:** transcription, word alignment, speaker diarization, language metadata.
- **Audio intelligence:** silence, loudness, speech energy, laughter/applause/music cues where feasible.
- **Visual intelligence:** scene/shot detection, sampled-frame descriptions, face/person/object detection, subject tracking.
- **Moment intelligence:** narrative completeness, hooks, topic relevance, emotional/audio/visual peaks, start/end quality, duplicate suppression, prompt matching.
- **Edit decision engine:** clip boundaries, reframing plan, captions, pacing, B-roll suggestions, music/SFX cues.
- **Studio UI:** media bin, candidate browser, preview, editable transcript, timeline, caption styling, export queue.
- **Render engine:** deterministic FFmpeg pipeline, presets, progress, cancellation, resumable jobs, output validation.

## Milestones

### 0.4.x — Intelligence foundation
- Replace the single heuristic ranker with a feature-based scoring pipeline.
- Preserve per-feature evidence and scoring explanations.
- Add prompt/topic filtering over transcript content.
- Add scene-boundary and audio-feature inputs behind optional analyzers.
- Build a repeatable evaluation corpus of short licensed/test clips and expected moment ranges.

### 0.4.5/0.4.6 — Project persistence and timeline operations (implemented)
- Versioned `.clipforge` JSON project schema.
- Atomic save/load and strict structural validation.
- Unit coverage for round-trip, unsupported versions, invalid data, and duplicate IDs.
- Desktop New/Open/Save/Save As controls now persist media selection and generation settings.
- Timeline model supports move, trim and split with source-time alignment; visual editing controls remain pending.

### 0.5.x — Visual intelligence
- [x] Initial FFmpeg abrupt scene-change detector (not yet wired into ranking/UI).
- Scene detection integration into candidate analysis and thumbnail/contact-sheet generation.
- Optional face/person detection and tracking.
- Subject-aware crop trajectories with smoothing and safe margins.
- Split-screen layouts for multi-speaker content.

### 0.6.x — Editing studio
- [x] UI-independent bounded undo/redo history for timeline edits.
- In-app preview and candidate review.
- Editable clip boundaries and transcript text.
- Caption themes, word emphasis, positioning, safe zones, and per-platform presets.
- Batch queue and GUI-integrated project lifecycle.

### 0.7.x — AI-assisted finishing
- B-roll recommendations and optional insertion.
- Audio cleanup, loudness normalization, silence/filler controls.
- Music/SFX suggestions with licensing-aware asset handling.
- Natural-language edit instructions translated into explicit, reviewable edit operations.

### 1.0 — Production release
- Stable Windows installer and model manager.
- Hardware capability detection and optional CUDA acceleration.
- Crash recovery, job resume, structured diagnostics, telemetry opt-in only.
- Regression suite, real-media benchmark suite, accessibility and usability pass.

## Research-backed implementation choices

- Use PySceneDetect as the first scene-boundary integration candidate. Its content/adaptive detectors identify shot changes and it has a documented Python API. Keep it optional until dependency and performance tests pass.
- Evaluate Ultralytics YOLO tracking for person/object tracks and crop guidance. It supports persistent track IDs and multiple tracker backends; select a small model and benchmark before making it a default dependency.
- Evaluate WhisperX as an optional alignment/diarization backend. It adds word-level alignment and speaker diarization, but has a heavier dependency footprint and model-access considerations. Keep faster-whisper as the simpler baseline.
- Treat OpusClip's product claims as a capability reference, not as proof that we can reproduce its proprietary model or virality prediction. Build our own transparent evaluation process.

## Release gates

A feature is not complete until:
- unit tests cover normal, boundary, and failure cases;
- integration tests exercise a real generated media fixture through FFmpeg;
- output streams, duration, dimensions, audio presence, and subtitle timing are validated;
- benchmark results state hardware, model, input duration, and whether GPU was used;
- GUI workflow is tested at common Windows display sizes;
- optional dependencies fail gracefully when absent.


## Onboarding and performance follow-up (v0.4.7)

- First-run guide is implemented and can be reopened from Help.
- FFprobe runs asynchronously; stale results are discarded.
- Activity log and UI event processing are bounded.
- Continue profiling large transcript candidate sets and media-library refreshes with representative long-form files.


## v0.4.9 onboarding follow-up

- Expanded the first-run guide into an actionable setup workflow with asynchronous environment diagnostics.
- Required dependencies and optional NVIDIA acceleration are reported separately.
- Continue with model-download guidance, first-project walkthrough, and user-facing troubleshooting for common setup failures.


## v0.4.10 regression closure
The v0.4.7 audit was checked against the newer v0.4.9 codebase and the confirmed applicable issues were fixed in v0.4.10. Priority after this hardening remains the PySide6 studio evaluation, embedded playback, media bin, visual timeline, editable captions, and semantic/multimodal moment analysis.


## v0.4.11 delivery
- Added ASS karaoke caption generation, cached transcript reuse, determinate stage progress, clip-report gallery details, audio normalization, hardware H.264 encoder discovery/fallback, and blur-fill vertical layout.
- Next: interactive preview, media bin, visual multitrack timeline, editable transcript/caption controls, and visual subject tracking.

## v0.5 editor workspace (in progress)

- [x] First media-bin / preview / inspector / multitrack timeline workspace
- [x] Basic timeline insertion, move, split, delete and undo/redo interactions
- [ ] Embedded video playback and frame-accurate seeking
- [ ] Trim handles, snapping, waveform and thumbnail generation
- [ ] Bind editor state to `.clipforge` project save/load
- [ ] Caption and transcript editing

## v0.5.0-alpha2 delivered

- Real preview-frame extraction and scrubbing controls, with FFmpeg fallback.
- Cached thumbnail and waveform extraction on worker threads.
- Trim handles and project persistence integration.
- Remaining editor work: smoother continuous playback (current playback advances a preview frame at a time), richer thumbnail strips, audio-only import UX, and full caption/transcript editing.


## v0.5.0-alpha3 delivered

Persistent FFmpeg playback, optional audio playback, Smart face export framing, opt-in semantic ranking, caption edit plus single-clip re-export, audio-only import, thumbnail strips, and normalized waveform rendering are now implemented. Remaining editor work includes more robust multi-clip playback transitions, richer transcript timing edits, and deeper real-world media compatibility testing.


## v0.5.0-beta1 delivered

- Timeline-order multi-clip playback with persistent per-clip decoding and optional audio handoff.
- Editor timed-SRT review, save, and single-clip re-export workflow.
- Cue timing preservation plus aligned word replacement and constrained retiming APIs.
- Next: full word-level visual timing lane, cross-clip audio mixing, transitions, and broader real-media playback profiling.


## v0.5.0-beta2 delivered

- Multi-track FFmpeg timeline export with cut/crossfade, delayed audio mixing, limiter, optional loudnorm, and editor Export control.
- Caption cue pills from SRT sidecars and keyboard editing shortcuts.
- Regression hardening for subtitle cue burning and transcript timestamp validation.

Remaining: full per-cue text-track rendering/position styling, encoder auto-selection across hardware, and broader media compatibility testing.

### 0.5.0-beta4 implementation update
- [x] Connect optional face-aware crop trajectories to timeline MP4 export, with safe center-crop fallback.
- [x] Apply the selected Clean, Bold Pop, Minimal Box, or Creator caption preset to burned timeline subtitles.
- [x] Add FFmpeg integration coverage for smart-reframe routing and Bold Pop styling.

### 0.5.0-beta5 implementation update
- [x] Serial background export queue with job lifecycle and queued/running cancellation.
- [x] Snapshot timeline state at enqueue time so edits made during rendering do not mutate an active export.
- [x] Editor export runs asynchronously and reports completion/failure without freezing the UI.
- [ ] Persist export preset preferences and add a multi-output batch export panel.


## v0.5.0-beta6 — Autosave & Export Profiles

- Atomic 60-second autosave and close-time recovery snapshots, with startup restore prompt.
- Local validated export profiles for Shorts, Reels, TikTok, landscape and square formats.
- Added autosave/recovery and export-profile regression tests.
