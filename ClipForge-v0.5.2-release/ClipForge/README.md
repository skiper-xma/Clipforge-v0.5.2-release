# ClipForge v0.5.2

**Turn long videos into short, reviewable vertical clips.**

ClipForge is a local-first, AI-assisted desktop tool. It uses Faster-Whisper to transcribe speech, a transparent heuristic to rank candidate moments, and FFmpeg to export vertical videos. Your videos are processed on your computer; ClipForge does not upload them to a cloud service.

> **Project status:** Experimental prototype (v0.5.2, reliability and performance pass). Review every exported clip before publishing. See [Project status](docs/PROJECT_STATUS.md) for known limitations.

## Features

- Guided first-run setup with live dependency checks, optional NVIDIA detection, export-folder readiness, and a copyable install command.

- Dark desktop interface with video metadata, quick presets, scan-step control, FFmpeg checks, activity status, and an exported-clip preview list.
- Local speech transcription using Faster-Whisper.
- Candidate moment scoring with explainable reasons.
- Vertical MP4 export with optional SRT or styled ASS karaoke captions, center-crop or blur-fill framing, optional -14 LUFS audio normalization, and automatic H.264 encoder fallback.
- Reusable transcript JSON cache to re-export with new prompts and settings without rerunning speech recognition.
- Export progress reporting and a clip gallery with score explanations and SRT access.
- Word-aligned SRT subtitle sidecars when Whisper word timing is available, transcript JSON, and CSV clip report.
- Command-line mode for advanced users.
- No paid API or subscription required.

## Requirements

- Windows 10 or 11.
- Python 3.10 or newer, installed with **Add Python to PATH** enabled.
- FFmpeg available on `PATH`.
- Internet connection for the first Whisper model download.

Python's standard Tkinter support is required for the desktop interface. It is included with most standard Windows Python installers.

## Quick start

1. Install Python 3.10+ and FFmpeg.
2. Download and extract this repository.
3. Double-click `install.bat` and wait for setup to finish.
4. Double-click `run.bat` to launch ClipForge.
5. Select a video, choose your settings, and click **Create clips**.

The first run downloads the selected Whisper model. For older or lower-powered computers, start with the `tiny` model and CPU mode. Exported clips and reports are saved in the chosen output folder.


### v0.5.0-alpha1 editor workspace

The main window now includes **Open editor**. The first editor surface provides a media bin, preview stage, inspector, visual video/audio/caption tracks, clip insertion, drag-to-move, split, delete, zoom and undo/redo. It is an early timeline editor, not yet a full playback editor: embedded playback, trim handles, waveform/thumbnails, caption editing and project persistence are still on the roadmap.

### v0.4.11 guided setup

The first-run guide checks Python, Tkinter, FFmpeg, FFprobe, Faster-Whisper, optional NVIDIA tooling, and the selected export location. This release also hardens subtitle-path handling, mobile-compatible H.264 pixel format, CLI aspect-ratio dimensions, Unicode prompt matching, timeline/project validation, and GUI project workflows.

## Command-line usage

After running `install.bat`, open a terminal in the project folder:

```powershell
.venv\Scripts\python.exe -m clipforge.engine "path\to\video.mp4" --model tiny --device cpu --compute-type int8 --clips 5 --min-seconds 20 --max-seconds 45 --step-seconds 10 --output output
```

Add `--burn-captions` to burn captions into the video. Use `--caption-format ass --caption-preset "Bold Pop"` for styled karaoke captions, or leave the default SRT format. SRT sidecars are generated either way. `--reuse-cached-transcript` reuses `output/transcript.json` only when its source-file metadata still matches; `--transcript PATH` can point at an explicit cache. Optional finishing switches include `--framing blur-fill` and `--audio-normalize` (-14 LUFS). Hardware H.264 encoders are detected automatically and fall back to `libx264` when unavailable.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
# Optional, if pytest is installed:
.venv\Scripts\python.exe -m pytest -q
```

The suite covers candidate selection, Unicode prompts, word-aligned and non-overlapping subtitles, real FFmpeg subtitle export and yuv420p compatibility, CLI aspect ratios, media rotation metadata, diagnostics, process cancellation, project persistence, timeline editing, and GUI startup/project workflows. GUI tests require a display; run under Xvfb on Linux.

## Output files

- `clip_XX.mp4`: exported vertical clips.
- `clip_XX.srt`: subtitle sidecars.
- `transcript.json`: speech transcript with timestamps.
- `clip_report.csv`: clip timing, score, score explanation, and transcript excerpt.

## Privacy and responsible use

- Transcription and video processing run locally after the model has been downloaded.
- The initial model download requires an internet connection.
- Only process footage you own, are licensed to use, or have permission to edit.
- Check music rights, platform rules, campaign requirements, and disclosure obligations before publishing.
- ClipForge does not guarantee views, revenue, or campaign acceptance.

## License

See [LICENSE](LICENSE).


### Export resolution

The desktop app offers 720p (recommended for older PCs) and 1080p vertical exports. The command-line interface continues to accept custom `--width` and `--height` values.


## Desktop workflow notes

- The desktop app uses Python's built-in Tkinter; no separate GUI framework is required.
- Choose **Fast · older PC** for a lightweight CPU workflow. The `tiny` Whisper model and 720p export are the sensible starting point on older laptops.
- Use **Cancel processing** to stop the engine and its FFmpeg child processes. A partially completed output folder may contain clips created before cancellation.
- The source picker reads duration and resolution with FFprobe when available.
- The exported-clip list lets you open a completed clip in your system video player.
- Whisper word timestamps are used to align subtitle chunks more closely to spoken words; a segment-level fallback remains for transcripts without word alignment.
- The Activity log contains the engine's diagnostic output. Automated moment scores are heuristic sorting hints, not predictions of audience performance.
- `clip_report.csv` records each exported clip's timestamps, score, score rationale, and transcript excerpt.

## Developer checks and benchmark

Run the tests from the project directory:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q app.py clipforge tests tools
python tools/benchmark_engine.py
```

The benchmark measures deterministic transcript-window selection only. It does **not** measure Whisper model loading/inference or FFmpeg encoding, which depend heavily on the video, CPU, model, and installed codecs.

### Prompt-guided moment discovery (v0.4.1)

The optional **Find moments about** field prioritizes transcript windows that overlap with the topic or moment description you enter. The engine also records explainable feature values for transcript signals, narrative completeness, explanatory structure, and prompt relevance in `clip_report.csv`. This is lexical prompt matching plus transparent heuristics, not a semantic embedding model or a trained virality predictor. A future release will add richer semantic and multimodal analysis.


## v0.4.3 compute and aspect ratios
- **CPU**: CPU transcription with INT8 compute.
- **CUDA**: NVIDIA GPU transcription with FP16 compute (requires compatible CUDA/cuDNN runtime).
- **Hybrid**: attempts CUDA/FP16 and falls back to CPU/INT8 if CUDA initialization or decoding fails. Hybrid is automatic fallback, not simultaneous CPU+GPU execution.
- Export formats: 9:16 vertical, 16:9 landscape, 1:1 square and 4:5 portrait. Select 720p or 1080p quality; dimensions are generated to preserve the selected ratio with encoder-compatible even dimensions.

### v0.4.4 desktop workflow and timeline foundation
- Keyboard shortcuts: `Ctrl+O` import, `Ctrl+Shift+O` choose output folder, `Ctrl+Enter` create clips, `F5` refresh the clip library, `Ctrl+L` clear the activity log, and `F1` show shortcut help.
- The new `clipforge.timeline` module provides a tested, UI-independent foundation for tracks, clip ranges, frame snapping, overlap checks, track locking and timeline duration. It is not yet a visible timeline editor or a media renderer.


### v0.4.7 onboarding and responsiveness

- Added a first-run guide covering source selection, presets, prompt guidance, exports, local processing, and dependency readiness. The guide can be reopened from Help.
- Video metadata probing now runs in a background thread, so large or unusual files cannot freeze the main window while FFprobe works. Stale metadata results are ignored when a newer source is selected.
- Activity log retention is capped at 2,000 lines and UI event processing is batched to keep the interface responsive during verbose processing runs.
- Hardened project validation against malformed track objects and invalid frame-rate values.

### v0.4.6 project workflow and timeline editing

- Added a versioned `.clipforge` JSON project format for timeline tracks, clip source ranges, media references, and export settings.
- Added File menu actions for New, Open, Save and Save As, with `Ctrl+S` and `Ctrl+Shift+N` shortcuts.
- Projects now preserve the selected source media and clip-generation settings as well as timeline data.
- Timeline tracks support validated move, trim and split operations while preserving source-time alignment.
- Strengthened validation for malformed track and clip values; project saves remain atomic.


### v0.4.8 timeline and visual-analysis foundations

- Added bounded, snapshot-based undo/redo history for timeline edits, including move, trim, split and remove operations. Failed edits roll back and do not pollute history.
- Timeline snapping now supports exact rational frame rates such as 30000/1001, and project files preserve the numerator and denominator.
- FFprobe metadata now exposes the source frame-rate ratio.
- Added an FFmpeg-backed scene-change detector. It identifies abrupt shot changes and is a visual-analysis signal, not semantic scene understanding; it is not yet wired into automatic clip ranking or the GUI.

### v0.5.0-alpha2 editor workspace

The editor now extracts real preview frames through optional PyAV (when installed) or FFmpeg's PNG image pipe, supports debounced timeline scrubbing, play/pause and frame stepping, and computes clip thumbnail/waveform data on background workers. Video imports create a linked audio waveform lane. Clip edge dragging trims source ranges with timeline undo/redo. Editor projects save and load through the existing `.clipforge` v1 format.

Optional accelerators are detected at runtime and are never required to launch the core application. PyAV, Pillow and NumPy improve preview/waveform paths; FFmpeg remains the fallback. `pysubs2`, OpenCV, sentence-transformers, Ruff, mypy, pytest and PySide6 are optional. Semantic prompt ranking continues to use the built-in Unicode lexical matcher when no semantic backend is configured.


### v0.5.0-alpha3 workflow upgrades

- **Continuous editor playback:** persistent FFmpeg frame decoding with a small bounded buffer, monotonic playback clock, optional `ffplay` audio, seeking and process cleanup.
- **Smart face framing:** select **Smart face** to sample face positions and follow a smoothed crop. OpenCV is optional; no-face or no-OpenCV cases fall back to Center crop.
- **Semantic prompt ranking (CLI opt-in):** pass `--semantic-model <local-model-path-or-name>` with a locally available sentence-transformers model. ClipForge never downloads a model automatically; without the optional package, existing Unicode lexical scoring remains active.
- **Caption review:** select a clip in the gallery, choose **Edit caption & re-render clip**, and save to update its SRT and render only that clip. Alpha3 report metadata is required, so older exports should be regenerated once.
- **Audio and thumbnails:** import WAV, MP3 or M4A directly onto the audio lane; longer video clips receive a cached thumbnail strip.

Example semantic CLI usage: `python -m clipforge.engine input.mp4 --prompt "space technology" --semantic-model ./models/all-MiniLM-L6-v2`. The model must already exist at the supplied local path or in the local model cache; loading is local-only and never downloads from a model hub.


### Editor workspace UI
The editor includes a responsive dark studio workspace with rounded action controls, a scrollable inspector, separated timeline clip headers, and Pillow-enhanced anti-aliased surfaces (with a native Tk fallback). See [docs/UI_REDESIGN.md](docs/UI_REDESIGN.md).


### v0.5.0-beta1 workflow upgrades

- Timeline playback now advances across consecutive video clips using one active persistent frame decoder at a time. Optional audio playback is restarted at clip boundaries.
- The Editor's **Transcript** action opens a timed SRT cue editor, saves an editable sidecar, and can re-render the selected clip without repeating transcription.
- Re-export accepts individual timed caption cues and preserves their SRT timing. The transcript module also exposes aligned word replacement and constrained word-retiming primitives.


### v0.5.0-beta2 timeline rendering

The Studio editor now exports the editable multi-track timeline to MP4. Video clips are composited at their timeline positions (including black gaps), overlapping audio clips are delayed and mixed with a safety limiter, and consecutive gapless clips can use FFmpeg video/audio crossfades. Audio tracks support mute and a persisted 0–2 gain value. The Export control is available in the editor. SRT sidecars beside source video are shown as caption cue pills on the CAPTIONS lane.

The renderer supports optional -14 LUFS loudness normalization through its Python API (`render_timeline(..., normalize_audio=True)`).

### AI Auto-Clip Studio (beta)
Open the Studio Editor, import a source video, then choose **✨ AI Auto-Clip**. The local pipeline reuses an unchanged transcript cache when possible, otherwise transcribes with Faster-Whisper, scores transcript and audio-energy signals, snaps boundaries to detected scene changes, and places selected moments with synced audio and generated caption cues on the timeline. Review and adjust the result before export. FFmpeg and Faster-Whisper are required for a full run; semantic ranking is opt-in by entering a locally available semantic model name.


### Session recovery and export profiles (beta6)

ClipForge writes an atomic recovery snapshot every 60 seconds and once when the editor closes. If an interrupted session is found on the next launch, the editor offers to restore it. Recovery snapshots are stored locally under `~/.clipforge/recovery.clipforge` (or `%LOCALAPPDATA%/.clipforge/` on Windows). The export profile module provides validated dimensions and bitrate defaults for Shorts, Reels, TikTok, landscape, and square output.

## v0.5.1 real-world shakedown checklist

Run `python tools/shakedown_check.py path/to/video.mp4 --preset shorts` before reporting a real-footage issue. Validate these five source classes on Windows and record results:

1. 45–90 minute 1080p podcast / talking-head recording.
2. 9:16 variable-frame-rate / 90°-rotated phone video.
3. `yuv444p` / OBS MKV screen recording or gaming capture.
4. Two-speaker / noisy audio with laughter or music.
5. Non-English / accented speech (Hindi, Hinglish, or Spanish).

Record Whisper model/device, export preset, A/V duration delta, output codecs/pixel format, and any fallback messages. Synthetic tests do not replace this real-footage pass.
