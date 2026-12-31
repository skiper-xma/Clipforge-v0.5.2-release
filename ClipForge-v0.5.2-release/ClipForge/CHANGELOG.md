## v0.5.2 — Bugfix, Slim & Performance Pass

- Reliability and performance-only maintenance release.

# Changelog

## v0.5.0-beta6 - Recovery & Export Profiles

- Added atomic periodic autosave snapshots and startup recovery for interrupted sessions.
- Recovery metadata includes the snapshot timestamp and project title; corrupt metadata does not invalidate a valid project snapshot.
- Added validated local export profiles for YouTube Shorts, Instagram Reels, TikTok, landscape YouTube, and square output.
- Autosave failures are isolated from the editing workflow and retried on the next interval.


## v0.4.11 - Caption, cache and export workflow upgrades
- Fixed v1 project loading so contradictory legacy `frame_rate` and rational numerator/denominator values are rejected before Timeline construction.
- Scene detection now converts subprocess timeouts into actionable RuntimeError messages naming the timeout and source file.
- Reworked onboarding into a compact adaptive dialog with independently scrollable setup content and a pinned Continue / Choose a video footer.
- Added styled ASS caption sidecars with four presets, per-word karaoke timing when word timestamps exist, bold outline/shadow, optional box background, and a vertical safe-zone position. SRT sidecars remain available.
- Added transcript JSON load/save helpers and CLI cache reuse (`--transcript`, `--reuse-cached-transcript`) to change prompts and export settings without rerunning Whisper.
- Added FFmpeg progress reporting and a stage progress/rough ETA display; Whisper reports transcription progress as segments are consumed.
- Expanded the gallery using `clip_report.csv` with duration, score, reasons and transcript excerpt, plus an Open SRT action.
- Added optional `loudnorm` audio normalization, automatic H.264 encoder discovery with libx264 fallback, and blur-fill framing for vertical exports.
- Added GUI controls for caption style, framing and audio normalization; kept all optional capabilities dependency-free beyond FFmpeg.
- Verification: 104 tests passed under Xvfb; compileall, synthetic ASS + blur-fill + loudnorm export, yuv420p and special-path subtitle export passed. Benchmark matched v0.4.10 baseline in the same environment within run variance.

## v0.4.10 - Reliability and compatibility hardening
- Fixed subtitle burn-in for paths containing spaces, apostrophes, brackets, commas, and other filtergraph-sensitive punctuation by staging SRT files under a neutral temporary filename and cleaning them up reliably.
- Forced H.264 exports to `yuv420p` for broader mobile, Safari, and QuickTime compatibility.
- Made CLI `--aspect-ratio` calculate dimensions when width/height are omitted; explicit dimensions remain supported. Added `--long-edge`.
- Made prompt relevance tokenization Unicode-aware for Hindi and accented Latin languages.
- Split oversized Whisper segments at word boundaries when word timing exists; retained skip behavior without alignment.
- Prevented overlapping SRT cues, added rotation-aware FFprobe dimensions, and made metadata probing degrade gracefully on timeout or OS errors.
- Moved process-tree termination off the Tk event loop and hardened Windows taskkill fallback.
- Hardened project loading/save-as state transitions, New Project resets, modal shortcut handling, startup preset consistency, and small-screen scrolling.
- Added `large-v3` and `distil-small.en` to the GUI model choices.
- Added regression and integration tests for the fixes above.

## v0.4.9 - Guided setup and environment diagnostics

- Expanded onboarding into an actionable setup guide with workflow steps, dependency status, optional NVIDIA detection, and export-folder readiness.
- Added asynchronous readiness checks so FFmpeg version probing and optional GPU detection do not block the Tk event loop.
- Added a copyable dependency installation command and direct FFmpeg download guidance.
- Made the automatic-onboarding opt-out explicit and unchecked by default; the guide remains available from Help.
- Corrected stale project window version labels and removed duplicate project-setting assignment.
- Added diagnostics unit tests and Xvfb GUI smoke tests.
- Verification: 69/69 tests passed under Xvfb with pytest; Python compilation, CLI help, scene-detection integration, and FFmpeg export/FFprobe validation passed. Standard no-display run: 67 passed, 2 GUI tests skipped as expected.

## v0.4.8 - Editing history and visual-analysis foundation

- Added bounded timeline undo/redo with rollback on failed edits and convenience operations for move, trim, split and remove.
- Added exact rational frame-rate support and project round-tripping for rates such as 30000/1001.
- FFprobe metadata now exposes source frame-rate numerator and denominator.
- Added FFmpeg-backed abrupt scene-change detection with thresholding, minimum spacing, timeout and decode-error handling.
- Verification: 60/60 unit tests, compilation, CLI help, Xvfb GUI smoke test, and a real two-scene FFmpeg fixture and synthetic export passed.
- PySide6 installation was attempted but blocked by unavailable package-index DNS; no GUI framework migration is claimed.

## v0.4.7 - Onboarding and responsiveness

- Added a first-run welcome guide with a four-step workflow, dependency readiness, and Help-menu access.
- Moved FFprobe source inspection to a background thread and discarded stale results when the selected source changes.
- Capped the activity log at 2,000 lines and batched UI event processing to prevent log bursts from monopolizing the Tk event loop.
- Hardened project validation against malformed tracks and mutated invalid frame rates.
- Verification: 46/46 unit tests, compileall, CLI help, and Xvfb onboarding GUI smoke test passed.

## v0.4.6 - Project workflow and timeline editing
- Connected project persistence to the desktop File menu with New, Open, Save and Save As.
- Added Ctrl+S and Ctrl+Shift+N shortcuts; projects retain selected source media and generation settings.
- Added timeline move, trim and split operations with source-time alignment and track-lock enforcement.
- Hardened project/timeline validation for malformed values and invalid track metadata.
- Expanded automated coverage to 44 tests and added GUI project save/load smoke verification.


## v0.4.3 - Hybrid compute and multi-format exports
- Added Hybrid transcription mode: try CUDA/FP16, then fall back to CPU/INT8 if GPU setup or decoding fails.
- Added 9:16, 16:9, 1:1 and 4:5 output aspect-ratio choices.
- Expanded integration validation to a 60-second source and four 15-second exports with audio.
- Added tests for hybrid fallback and explicit CPU behavior.

## v0.4.0 - Studio workflow and caption accuracy

- Added FFprobe-based source metadata (duration, resolution, and file size) without making FFprobe mandatory for file selection.
- Added an exported-clip gallery with one-click preview in the system video player.
- Isolated the engine process tree so cancellation can stop FFmpeg descendants instead of leaving orphan encoders running.
- Enabled Faster-Whisper word timestamps and used them to generate better-aligned subtitle chunks, with a safe fallback for unaligned transcripts.
- Added tests for word-timed captions, clip-boundary trimming, media metadata formatting, and process isolation settings.
- Kept the GUI on standard-library Tkinter and avoided adding heavyweight dependencies.


## v0.3.3 - Stability and workflow refinement

- Added selectable 720p and 1080p vertical export sizes in the desktop app.
- Made the recommended 720p export the default to reduce processing and encoding load on older PCs.
- Updated presets to select sensible export sizes.
- Rejected non-finite scan-step values in the GUI before starting a processing job.
- Kept the existing local transcription, scoring, export, and CLI engine intact.


## v0.3.1 - final reliability pass
- Fixed `--step-seconds` being accepted but not used by candidate selection; candidate starts are now spaced by the configured step.
- Added finite-number and speech-gap validation to candidate generation.
- Added early input-file checks to the export function and output-directory validation to the CLI and desktop app.
- Improved desktop activity-log responsiveness by launching the engine in unbuffered mode.
- Added tests for candidate spacing, invalid timing values, and missing input files.
- Verified a synthetic 5-second vertical MP4 export with both video and audio streams using FFmpeg/FFprobe.

## v0.3.0 - usability and reliability refinement
- Added a desktop interface using Python's built-in Tkinter, with video/output pickers, simple clip settings, activity log, and background processing.
- `run.bat` now launches the desktop app; the command-line engine remains available for advanced use.
- Added clearer handling when speech exists but no clip fits the requested duration.
- Added H.264-compatible even-dimension validation and clearer FFmpeg export diagnostics.
- Added `.gitignore` rules to keep virtual environments, generated videos, outputs, and local secrets out of version control.
- Expanded automated tests for export dimension validation.

## v0.2.0
- Candidate windows are bounded by requested minimum and maximum duration.
- Improved overlapping-window exploration and temporal duplicate suppression.
- Added explainable heuristic score reasons in the CSV report.
- Improved filler phrase handling and subtitle sidecars.
- Added configurable clip count, duration, step, and output dimensions.
- Added unit tests for candidate selection and subtitle generation.

## Known limitations
- Clip ranking remains heuristic, not a trained virality predictor.
- Captions use Whisper word timing when available, with a segment-level fallback for unaligned transcripts.
- Real-world transcription quality and performance must be validated with authorized footage on the target computer.

## v0.3.1 release packaging cleanup
- Standardized the repository layout and renamed the license file to `LICENSE`.
- Removed local marketplace/age research notes from the public product repository; those are not application documentation.
- Removed generated Python bytecode/cache files from the release archive.
- Added `.gitattributes` and tightened `.gitignore` for cleaner cross-platform commits.
- Fixed blank input/output fields in the desktop app so they are rejected before path handling.
- Added finite-number validation for CLI timing arguments.
- Added `docs/PROJECT_STATUS.md` to make prototype limitations explicit.

## Unreleased - GUI refresh

- Rebuilt the desktop layout with a dark, higher-contrast ClipForge studio interface.
- Added Fast, Balanced, and Higher quality presets for quicker setup.
- Added optional scan-step control, matching the engine's existing CLI capability.
- Added selected-video filename and file-size feedback.
- Added FFmpeg availability check and clearer run status messages.
- Added a clearable activity log and more useful validation messages.
- Kept the interface dependency-free with Python's standard-library Tkinter.


## v0.3.4 - GUI and reliability pass

- Added a Cancel processing control and confirmation when closing during an active job.
- Cancellation is reported as cancellation rather than a generic processing failure.
- Expanded robustness tests for non-finite transcript timestamps, candidate de-duplication, and empty subtitle ranges.
- Added a repeatable CPU microbenchmark for transcript candidate selection.
- Documented developer checks, benchmark scope, and older-PC settings.

## v0.4.1 - Explainable moment intelligence

- Replaced single-signal candidate ranking with a transparent feature-based score combining transcript hooks, narrative completeness, explanatory structure, and optional prompt relevance.
- Added optional topic/moment prompt filtering to the engine CLI and desktop GUI.
- Export reports now include per-feature scores so users can understand why a moment ranked well.
- Added regression coverage for prompt ranking, filtering, and feature evidence.
- Explicitly retain heuristic-scoring limitations: scores are not trained predictions of virality or audience retention.

## v0.4.2 - Test hardening and hardware options
- Prompt-guided discovery now prioritizes matching moments without discarding all non-matching fallback candidates. This avoids empty results when the speaker paraphrases a requested topic.
- Added a GUI compute-device selector for CPU and CUDA. CUDA uses float16; CPU uses int8. CUDA requires a compatible NVIDIA setup and is not auto-detected.
- Updated the interface version and hardware guidance.
- Regression suite: 23 tests passing; synthetic FFmpeg export with burned subtitles verified at 720x1280.

## v0.4.4 — Desktop workflow foundation
- Added File, Edit and Help menus with discoverable keyboard shortcuts.
- Added shortcuts for import, output-folder selection, clip creation, gallery refresh, activity-log clearing and shortcut help.
- Added a UI-independent timeline data model with tracks, clips, frame snapping, overlap validation, locking and duration calculation.
- Added timeline-model regression tests as the foundation for the upcoming visual editor.


## v0.4.5 — Project persistence foundation
- Added versioned `.clipforge` project serialization and loading for timeline structure, source media references, and export settings.
- Saves are atomic; malformed, unsupported-version, duplicate-ID, invalid-timing, and non-JSON settings are rejected.
- Added persistence round-trip and invalid-document tests.
- Corrected the locked-track load order so clips are restored before the saved lock state is applied.


## v0.4.7 - Onboarding and responsiveness

- Added a repeatable first-run guide and dependency readiness hints.
- Moved FFprobe metadata inspection off the Tk main thread and ignored stale asynchronous results.
- Bounded activity log memory use and limited event processing per UI tick.
- Strengthened project validation for malformed tracks and invalid frame rates.

## v0.5.0-alpha1 - First visual editor workspace

- Added an opt-in editor window with a media bin, preview stage, inspector and visual multi-track timeline.
- Added media import, timeline insertion, click-to-position playhead, drag-to-move clips, split, delete, zoom, and model-backed undo/redo.
- Reuses the existing rational-frame-rate timeline model and history layer; the stable AI clipping workflow remains available in the main window.
- This is an early editing surface: preview playback, waveform rendering, trim handles, captions editing and project save/load integration are not yet implemented.

## v0.5.0-alpha2 - Preview and timeline editing foundation

- Added optional media capability detection and a PyAV/Pillow preview path with an FFmpeg PNG-pipe fallback; no new mandatory runtime dependencies.
- Added asynchronous preview-frame extraction, debounced playhead scrubbing, preview play/pause and frame stepping.
- Added cached timeline thumbnails and normalized audio waveform strips, computed on worker threads.
- Added edge-drag trim editing with `TimelineHistory` undo/redo, corrected ruler origin, canvas-coordinate drag math, Linux wheel zoom, and monotonic clip IDs.
- Connected editor media-bin and timeline persistence to the existing `.clipforge` v1 project format.
- Corrected ASS karaoke colour contrast, long-caption chunking, Minimal Box alpha/layer/coordinate behavior, and standard `BorderStyle: 1`.
- Added optional `pysubs2` import detection; the standard-library ASS writer remains the reliable fallback.
- Added optional `clipforge/semantic.py` and `clipforge/reframing.py` adapters; no automatic model downloads and graceful fallback to lexical scoring/center framing.


## v0.5.0-alpha3 - Continuous playback and smarter workflow

- Replaced timer-driven per-frame FFmpeg preview extraction during playback with a persistent raw-RGB FFmpeg reader, bounded frame buffering, monotonic timing, optional ffplay audio, seek restart and teardown.
- Added Smart face export framing with sampled face-center trajectory smoothing and crop-bound clamping; missing OpenCV or undetected faces fall back to center crop.
- Added opt-in semantic candidate ranking through `--semantic-model`; no model is downloaded automatically and lexical ranking remains the fallback.
- Added caption editing in the clip gallery and single-clip sidecar regeneration/re-export without repeating Whisper transcription.
- Added audio-only WAV/MP3/M4A import and multi-sample cached video thumbnail strips.
- Added optional peak-relative waveform normalization and fixed ASS karaoke word isolation across overlapping Whisper segments.
- Expanded clip reports with source, source range, output dimensions and framing metadata; `.clipforge` v1 remains unchanged.
- Added playback lifecycle, smart-framing bounds/fallback, waveform normalization and single-clip re-export tests.


## v0.5.0-alpha3 UI refresh
- Reworked the Editor Workspace into a dark studio layout with responsive action pills, scrollable metric-card inspector, and clearer preview controls.
- Added Pillow-supersampled rounded button and timeline surfaces with native Tk fallback.
- Separated timeline clip headers from thumbnail and waveform content; expanded vertical track spacing.


## v0.5.0-alpha3 Studio polish

- Refresh the preview timecode after every timeline redraw so edits, history operations, and imports immediately update total duration.
- Render normalized audio waveform bars across the complete clip width.
- Rework Media Bin assets into two-line filename and metadata cards.
- Replace the horizontal timeline scrollbar with a slim dark canvas control.
- Correct the Editing Notes undo/redo wording.
- Preserve two-sample face-pan endpoints and apply a median filter to longer trajectories.
- Resolve FFmpeg through the shared engine binary check for single-clip re-export.


## v0.5.0-beta1 - Multi-clip playback and timed transcript editing

- Added timeline-order playback sequencing across consecutive video clips, with one active persistent FFmpeg frame reader and per-clip optional ffplay audio. Playback advances across clip boundaries and handles gaps by moving to the next clip boundary.
- Added an editor Transcript action for timed SRT cue editing, sidecar saving, and single-clip re-rendering without rerunning Whisper.
- Added SRT parsing and cue-preserving sidecar writing utilities, retaining independent cue start/end times through re-export.
- Added word-level transcript editing primitives for replacing aligned words and retiming them within neighbouring word and cue boundaries.
- Added regression coverage for sequence resolution, word edits, SRT cue timing preservation, and multi-cue single-clip export.


## v0.5.0-beta2 - Multi-track timeline rendering

- Added FFmpeg timeline renderer with timeline-position compositing, black gaps, audio delay/mixing, limiter, optional loudness normalization, and cut/crossfade modes.
- Added editor Export control, caption cue pills from source SRT sidecars, and timeline keyboard shortcuts.
- Added persisted per-audio-track mute/gain handling while keeping older `.clipforge` v1 projects readable.
- Fixed blank-caption-text cue burning, non-finite word retiming, and invalid SRT minute/second parsing.
- Added synthetic FFmpeg integration coverage for multi-clip export, delayed overlapping audio, xfade/acrossfade, and caption-sidecar regression.

## v0.5.0-beta3 - One-Click AI Auto-Clip Studio
- Added UI-independent `clipforge.auto_clip` orchestration with source-identity transcript cache reuse, local Whisper transcription, transcript scoring, optional semantic ranking, FFmpeg RMS audio-energy boosts, and scene-boundary snapping.
- Added synced VIDEO 1 / AUDIO 1 / CAPTIONS timeline population, word-timed SRT cue generation, safe word-boundary silence/filler removal, and one-step timeline undo integration.
- Added the Editor's AI Auto-Clip modal with model/device, prompt, clip-count/duration, caption preset, and cleanup/burn controls; background worker progress is marshalled back to Tk safely.
- Fixed caption pill overflow using measured text ellipsizing.
- Added synthetic FFmpeg export and pipeline regression coverage.

### v0.5.0-beta3 UI stabilization pass
- Rebalanced the Studio shell for a 1280×800 workspace with compact grouped toolbar actions and safe right-side padding.
- Removed redundant CAPTIONS track container blocks; timed caption pills are now the only caption-track visuals.
- Added a thumbnail fallback treatment and larger cached timeline thumbnails; auto-clip imports ensure their source appears in the Media Bin.
- Moved `ellipsize_caption` into the Tk-free `clipforge.captions` module so caption layout tests run without Tk installed.
- Verified the complete suite both headlessly (Tk import blocked) and under Xvfb.


## v0.5.0-beta4 - Smart Reframing & Caption Presets

- Connected the existing optional face-detection crop trajectory to multi-track timeline export. When enabled, each video clip samples face centers and applies a smoothed, bounds-clamped crop; missing OpenCV, failed samples, or absent faces gracefully fall back to the existing center crop.
- Connected the Auto-Clip caption preset label to timeline rendering. Clean, Bold Pop, Minimal Box, and Creator now use distinct FFmpeg subtitle styles when burned into the final MP4.
- Kept smart reframing opt-in and preserved the default export path and `.clipforge` project schema.
- Added FFmpeg integration tests for smart-reframe routing and Bold Pop caption styling.

## v0.5.0-beta5 — Export Queue & Workflow Reliability
- Added a serial, background export queue with immutable timeline snapshots, job states, failure reporting, and cancellation for queued/running jobs.
- Added cooperative FFmpeg process termination for queued exports while preserving the existing synchronous renderer API.
- Moved timeline export out of the Tk event loop and added a compact export status dialog.
- Export jobs run one at a time to avoid competing for CPU/GPU resources and corrupting shared output state.

## v0.5.1 real-world shakedown checklist

Run `python tools/shakedown_check.py path/to/video.mp4 --preset shorts` before reporting a real-footage issue. Validate these five source classes on Windows and record results:

1. 45–90 minute 1080p podcast / talking-head recording.
2. 9:16 variable-frame-rate / 90°-rotated phone video.
3. `yuv444p` / OBS MKV screen recording or gaming capture.
4. Two-speaker / noisy audio with laughter or music.
5. Non-English / accented speech (Hindi, Hinglish, or Spanish).

Record Whisper model/device, export preset, A/V duration delta, output codecs/pixel format, and any fallback messages. Synthetic tests do not replace this real-footage pass.

## v0.5.1 — Real-World Reliability

- Hardened export queue state transitions under the queue lock; shutdown joins safely and running cancellation propagates to FFmpeg process groups with partial-output cleanup.
- Added a cached, real synthetic-frame H.264 encoder probe. Hardware encoder failures select `libx264` and emit an explicit fallback message.
- Normalized Whisper segment/word timing to finite, monotonic values bounded by source duration.
- Bounded thumbnail storage with an LRU cache primitive and capped editor thumbnail entries; reduced waveform extraction PCM rate to bound 90-minute memory use.
- Added cross-platform installed-font resolution and Unicode subtitle escaping coverage.
- Added structured diagnostics, `tools/shakedown_check.py`, and backend-boundary documentation.
- Preserved the `.clipforge` v1 schema and optional ML/CV dependency model.
