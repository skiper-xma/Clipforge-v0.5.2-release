"""Optional media helpers. Core ClipForge remains dependency-free beyond Tk/FFmpeg.

PyAV, Pillow and NumPy are opportunistic accelerators; FFmpeg PNG extraction is
always available as the fallback when the ffmpeg executable is installed.
"""
from __future__ import annotations

import importlib.util
from collections import OrderedDict
import io
import subprocess
import math
from pathlib import Path
from typing import Any

try:  # pragma: no cover - availability varies by host
    import av  # type: ignore
except ImportError:  # pragma: no cover
    av = None
try:  # pragma: no cover
    from PIL import Image, ImageTk  # type: ignore
except ImportError:  # pragma: no cover
    Image = ImageTk = None
try:  # pragma: no cover
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover
    np = None



class BoundedFrameCache:
    """Small byte-bounded LRU cache for decoded thumbnail PNGs."""
    def __init__(self, max_bytes: int = 32 * 1024 * 1024, max_items: int = 256):
        self.max_bytes = max(1, int(max_bytes)); self.max_items = max(1, int(max_items))
        self._items: OrderedDict[Any, bytes] = OrderedDict(); self._bytes = 0

    def get(self, key: Any) -> bytes | None:
        value = self._items.get(key)
        if value is not None: self._items.move_to_end(key)
        return value

    def put(self, key: Any, value: bytes) -> None:
        payload = bytes(value)
        if len(payload) > self.max_bytes: return
        old = self._items.pop(key, None)
        if old is not None: self._bytes -= len(old)
        self._items[key] = payload; self._bytes += len(payload)
        while self._bytes > self.max_bytes or len(self._items) > self.max_items:
            _, removed = self._items.popitem(last=False); self._bytes -= len(removed)

    def __contains__(self, key: Any) -> bool: return key in self._items
    def __getitem__(self, key: Any) -> bytes: return self._items[key]
    def __setitem__(self, key: Any, value: bytes) -> None: self.put(key, value)
    def move_to_end(self, key: Any) -> None: self._items.move_to_end(key)
    def popitem(self, last: bool = True):
        key, value = self._items.popitem(last=last); self._bytes -= len(value); return key, value
    def __len__(self) -> int: return len(self._items)
    @property
    def bytes_used(self) -> int: return self._bytes

def available() -> dict[str, bool]:
    return {name: importlib.util.find_spec(name) is not None for name in
            ("av", "PIL", "numpy", "pysubs2", "cv2", "mediapipe",
             "sentence_transformers", "ollama", "ruff", "mypy", "pytest", "PySide6")}


def extract_png(path: str | Path, seconds: float, *, width: int = 960) -> bytes:
    """Decode one frame using PyAV when present, otherwise FFmpeg image2pipe."""
    from .engine import require_ffmpeg
    source = str(path)
    seconds = max(0.0, float(seconds))
    if av is not None and Image is not None:
        try:
            with av.open(source) as container:
                stream = next(s for s in container.streams if s.type == "video")
                start_time = float(stream.start_time * stream.time_base) if stream.start_time is not None else 0.0
                target = seconds + start_time
                container.seek(int(target / float(stream.time_base)), stream=stream, backward=True)
                for frame in container.decode(stream):
                    if frame.time is not None and frame.time >= target:
                        image = frame.to_image()
                        if width and image.width > width:
                            image.thumbnail((width, width * 4))
                        output = io.BytesIO(); image.save(output, format="PNG")
                        return output.getvalue()
        except Exception:
            pass  # corrupt/unseekable PyAV decode gets the robust FFmpeg path
    command = [require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{seconds:.4f}",
               "-i", source, "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2",
               "-f", "image2pipe", "-vcodec", "png", "-"]
    result = subprocess.run(command, capture_output=True, timeout=20, check=False)
    if result.returncode or not result.stdout:
        raise RuntimeError(result.stderr.decode("utf-8", "replace")[-1000:] or "Could not decode preview frame")
    return result.stdout


def extract_png_batch(path: str | Path, timestamps, *, width: int = 160) -> list[tuple[float, bytes]]:
    """Extract requested frames with one PyAV open; FFmpeg fills missing frames."""
    from .engine import require_ffmpeg
    requested = sorted({max(0.0, float(t)) for t in timestamps if math.isfinite(float(t))})
    if not requested:
        return []
    results: dict[float, bytes] = {}
    if av is not None and Image is not None:
        try:
            with av.open(str(path)) as container:
                stream = next(s for s in container.streams if s.type == "video")
                base = float(stream.start_time * stream.time_base) if stream.start_time is not None else 0.0
                # Seek once, then decode forward in presentation order.
                container.seek(int((base + requested[0]) / float(stream.time_base)), stream=stream, backward=True)
                pending = iter(requested); target = next(pending, None)
                for frame in container.decode(stream):
                    if frame.time is None:
                        continue
                    while target is not None and frame.time >= base + target:
                        image = frame.to_image()
                        if width and image.width > width:
                            image.thumbnail((width, width * 4))
                        out = io.BytesIO(); image.save(out, format="PNG")
                        results[target] = out.getvalue()
                        target = next(pending, None)
                    if target is None:
                        break
        except Exception:
            pass
    for stamp in requested:
        if stamp not in results:
            results[stamp] = extract_png(path, stamp, width=width)
    return [(stamp, results[stamp]) for stamp in requested]


def waveform_peaks(path: str | Path, *, bins: int = 180, normalize: bool = False) -> list[float]:
    """Return bounded-memory waveform peaks, aborting above 16 MiB PCM."""
    from .engine import require_ffmpeg
    bins = max(1, int(bins))
    command = [require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path),
               "-vn", "-ac", "1", "-ar", "200", "-f", "s16le", "-"]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    chunks = []; total = 0
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > 16 * 1024 * 1024:
                proc.kill(); proc.communicate(timeout=5)
                raise RuntimeError("Waveform PCM exceeded the 16 MiB safety limit")
            chunks.append(chunk)
        stderr = proc.stderr.read() if proc.stderr else b""
        code = proc.wait(timeout=10)
        if code:
            raise RuntimeError(stderr.decode("utf-8", "replace")[-1000:])
    finally:
        if proc.poll() is None:
            proc.kill(); proc.wait()
    raw = b"".join(chunks)
    if np is not None:
        samples = np.frombuffer(raw, dtype=np.int16)
        if not len(samples): return []
        chunks_np = np.array_split(samples, min(bins, len(samples)))
        peaks = [float(np.max(np.abs(chunk))) / 32768.0 if len(chunk) else 0.0 for chunk in chunks_np]
    else:
        import array
        samples = array.array("h"); samples.frombytes(raw)
        if not samples: return []
        size = max(1, (len(samples) + bins - 1) // bins)
        peaks = [max((abs(x) for x in samples[i:i + size]), default=0) / 32768.0 for i in range(0, len(samples), size)]
    if normalize and peaks:
        maximum = max(peaks)
        if maximum > 0: peaks = [value / maximum for value in peaks]
    return peaks
