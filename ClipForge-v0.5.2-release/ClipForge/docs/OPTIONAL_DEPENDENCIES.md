# Optional dependency check (development environment)

Core ClipForge continues to require no new Python packages. FFmpeg/ffprobe are external media tools already used by the app.

| Package / capability | Environment result | Behavior |
|---|---|---|
| Pillow (`PIL`) | Available | Optional image support; Tk can still display FFmpeg PNG bytes directly. |
| NumPy | Available | Faster waveform peak reduction; standard-library `array` fallback tested. |
| OpenCV (`cv2`) | Available | Optional Haar face-center detection module; no face means existing crop modes remain. |
| PyAV (`av`) | Unavailable | FFmpeg PNG image2pipe preview fallback is active and tested. |
| pysubs2 | Unavailable | Standard-library ASS writer remains active. |
| sentence-transformers | Unavailable | Existing Unicode lexical prompt overlap remains active; no model is downloaded automatically. |
| mediapipe | Unavailable | OpenCV is the optional face detector in this environment. |
| ollama Python client | Unavailable | No Ollama integration is enabled; lexical scoring remains the fallback. |
| pytest | Available | Existing unittest suite remains the release gate. |
| Ruff / mypy | Unavailable | Static lint/type checks were not run. |
| PySide6 | Unavailable | Tkinter remains the supported desktop UI. |

An installation attempt for PyAV and development tools was blocked by package-index DNS resolution (`Temporary failure in name resolution`). No dependency was added to mandatory requirements.
