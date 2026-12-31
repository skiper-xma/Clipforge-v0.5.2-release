"""Cross-platform helpers for managing ClipForge child processes."""
from __future__ import annotations

import os
import signal
import subprocess


def process_group_options() -> dict[str, object]:
    """Return Popen options that isolate the engine and its FFmpeg children."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def terminate_process_tree(process: subprocess.Popen[object], timeout: float = 3.0) -> None:
    """Terminate an engine process and its descendants without blocking indefinitely."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        # taskkill /T is needed because terminating Python alone can orphan FFmpeg.
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=max(timeout, 1.0),
            )
        except (subprocess.TimeoutExpired, OSError):
            # Cancellation is best-effort; never let a missing/hung taskkill
            # crash the caller or Tk event loop.
            try:
                process.terminate()
            except OSError:
                pass
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
