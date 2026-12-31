"""Persistent FFmpeg raw-frame playback with bounded buffering and safe teardown."""
from __future__ import annotations

import queue
import shutil
import subprocess
import threading
from typing import Optional


class FFmpegFrameReader:
    """Decode raw RGB frames in one FFmpeg process; never spawn per frame.

    The worker keeps at most ``buffer_size`` decoded frames. ``seek`` replaces
    the decoder process, while ``close`` terminates and joins the worker.
    """

    def __init__(self, source: str, *, start: float = 0.0, fps: float = 30.0,
                 width: int = 960, height: int = 540, buffer_size: int = 3,
                 ffmpeg: str | None = None):
        self.source = source
        self.start = max(0.0, float(start))
        self.fps = max(1.0, float(fps))
        self.width, self.height = max(2, width), max(2, height)
        self.buffer_size = max(1, buffer_size)
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg") or "ffmpeg"
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=self.buffer_size)
        self._stop = threading.Event()
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._closed = False
        self._eof = threading.Event()

    def start_reader(self) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("Frame reader is closed")
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear(); self._eof.clear()
            self._thread = threading.Thread(target=self._decode, name="ClipForgeFrameReader", daemon=True)
            self._thread.start()

    def _decode(self) -> None:
        command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{self.start:.4f}",
                   "-re", "-i", self.source, "-an", "-vf",
                   f"scale={self.width}:{self.height}:force_original_aspect_ratio=decrease,pad={self.width}:{self.height}:(ow-iw)/2:(oh-ih)/2",
                   "-r", f"{self.fps:.6f}", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        process = None
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            with self._lock:
                if self._stop.is_set():
                    process.terminate(); process.wait(timeout=2); return
                self._process = process
            frame_size = self.width * self.height * 3
            while not self._stop.is_set() and process.stdout is not None:
                data = bytearray()
                while len(data) < frame_size and not self._stop.is_set():
                    block = process.stdout.read(frame_size - len(data))
                    if not block:
                        break
                    data.extend(block)
                if len(data) != frame_size:
                    break
                frame = bytes(data)
                try:
                    self.frames.put_nowait(frame)
                except queue.Full:
                    try: self.frames.get_nowait()
                    except queue.Empty: pass
                    try: self.frames.put_nowait(frame)
                    except queue.Full: pass
            if not self._stop.is_set():
                process.wait()
        except OSError:
            pass
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
            if process and process.poll() is None:
                process.terminate()
                try: process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()
            if process and process.stdout:
                process.stdout.close()
            self._eof.set()

    def get_frame(self, timeout: float = 0.0) -> bytes | None:
        try:
            return self.frames.get(timeout=max(0.0, timeout))
        except queue.Empty:
            return None

    @property
    def eof(self) -> bool:
        return self._eof.is_set() and self.frames.empty()

    def seek(self, seconds: float) -> None:
        with self._lock:
            if self._closed: return
            self._stop.set()
            process = self._process
            if process and process.poll() is None:
                process.terminate()
            thread = self._thread
        if thread and thread.is_alive(): thread.join(timeout=3)
        while True:
            try: self.frames.get_nowait()
            except queue.Empty: break
        self.start = max(0.0, float(seconds))
        self._stop.clear(); self._eof.clear()
        self._thread = threading.Thread(target=self._decode, name="ClipForgeFrameReader", daemon=True)
        self._thread.start()

    def close(self) -> None:
        with self._lock:
            if self._closed: return
            self._closed = True; self._stop.set()
            process = self._process
            thread = self._thread
        if process and process.poll() is None:
            process.terminate()
            try: process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()
        if thread and thread.is_alive(): thread.join(timeout=3)
        with self._lock: self._process = None


class PlaybackSequence:
    """Timeline-order video sequence resolver used for gap-aware multi-clip playback.

    It deliberately leaves decoding to ``FFmpegFrameReader`` so only one media
    decoder is alive at a time. Gaps are represented as boundaries and may be
    skipped by the UI's playback policy.
    """

    def __init__(self, clips):
        self.clips = tuple(sorted((clip for clip in clips if getattr(clip, "kind", None) == "video"),
                                  key=lambda clip: (clip.timeline_start, clip.id)))

    def at(self, timeline_time: float):
        return next((clip for clip in self.clips
                     if clip.timeline_start <= timeline_time < clip.timeline_end), None)

    def next_after(self, timeline_time: float):
        return next((clip for clip in self.clips
                     if clip.timeline_start >= timeline_time), None)

    def following(self, clip):
        if clip is None:
            return None
        return next((item for item in self.clips if item.timeline_start >= clip.timeline_end), None)
