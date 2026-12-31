"""Non-invasive installation and environment diagnostics for ClipForge."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: str  # ready, warning, required
    detail: str


def _binary_check(name: str, args: tuple[str, ...] = ("-version",)) -> CheckResult:
    executable = shutil.which(name)
    if not executable:
        required = name == "ffmpeg"
        return CheckResult(name, "required" if required else "warning", "Not found on PATH")
    try:
        result = subprocess.run(
            [executable, *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=4, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return CheckResult(name, "warning", "Found, but version check timed out or failed")
    if result.returncode != 0:
        return CheckResult(name, "warning", "Found, but could not run successfully")
    first_line = (result.stdout or result.stderr).splitlines()
    detail = first_line[0].strip()[:120] if first_line else "Available"
    return CheckResult(name, "ready", detail)


def collect_readiness(output_dir: str | os.PathLike[str] | None = None) -> list[CheckResult]:
    """Collect lightweight checks; safe to call from a background thread."""
    results: list[CheckResult] = []
    version_ok = sys.version_info >= (3, 10)
    results.append(CheckResult(
        "Python", "ready" if version_ok else "required",
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        + (" · supported" if version_ok else " · requires Python 3.10+"),
    ))
    try:
        tkinter_available = importlib.util.find_spec("tkinter") is not None
    except (ImportError, ValueError):
        tkinter_available = False
    results.append(CheckResult(
        "Tkinter", "ready" if tkinter_available else "required",
        "Desktop UI support available" if tkinter_available else "Tkinter is missing from this Python installation",
    ))
    results.append(_binary_check("ffmpeg"))
    results.append(_binary_check("ffprobe"))
    try:
        whisper_available = importlib.util.find_spec("faster_whisper") is not None
    except (ImportError, ValueError):
        whisper_available = False
    results.append(CheckResult(
        "Faster-Whisper", "ready" if whisper_available else "required",
        "Installed" if whisper_available else "Install with: python -m pip install -r requirements.txt",
    ))

    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        results.append(CheckResult("NVIDIA GPU", "warning", "No NVIDIA management utility found · CPU mode remains available"))
    else:
        try:
            gpu = subprocess.run(
                [nvidia_smi, "-L"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=4, check=False,
            )
            detail = (gpu.stdout or gpu.stderr).strip().splitlines()
            if gpu.returncode == 0 and detail:
                results.append(CheckResult(
                    "NVIDIA GPU", "warning",
                    f"{detail[0][:90]} · CUDA runtime compatibility not yet verified",
                ))
            else:
                results.append(CheckResult("NVIDIA GPU", "warning", "Utility found, but no GPU was confirmed"))
        except (OSError, subprocess.TimeoutExpired):
            results.append(CheckResult("NVIDIA GPU", "warning", "GPU check timed out · CPU mode remains available"))

    destination = Path(output_dir).expanduser() if output_dir else Path.home()
    if destination.exists() and not destination.is_dir():
        writable = False
    else:
        probe = destination
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        writable = probe.is_dir() and os.access(probe, os.W_OK)
    results.append(CheckResult(
        "Export location", "ready" if writable else "warning",
        f"Writable or creatable: {destination}" if writable else f"Choose a writable folder (current: {destination})",
    ))
    return results


@lru_cache(maxsize=4)
def probe_h264_encoder(ffmpeg: str | None = None) -> CheckResult:
    """Actually encode a tiny synthetic frame to validate driver-backed encoders."""
    import tempfile
    executable = ffmpeg or shutil.which("ffmpeg")
    if not executable:
        return CheckResult("H.264 encoder", "required", "FFmpeg unavailable")
    try:
        listing = subprocess.run([executable, "-hide_banner", "-encoders"], capture_output=True,
                                text=True, timeout=8, check=False)
        text = (listing.stdout or "") + (listing.stderr or "")
        candidates = [name for name in ("h264_nvenc", "h264_qsv", "h264_amf", "libx264")
                      if name in text]
        for encoder in candidates:
            with tempfile.TemporaryDirectory(prefix="clipforge_encoder_probe_") as folder:
                target = str(Path(folder) / "probe.mp4")
                result = subprocess.run([executable, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "color=c=black:s=64x64:r=1:d=0.2", "-frames:v", "1", "-an",
                    "-c:v", encoder, "-pix_fmt", "yuv420p", "-y", target], capture_output=True,
                    text=True, timeout=12, check=False)
                if result.returncode == 0 and Path(target).is_file() and Path(target).stat().st_size:
                    return CheckResult("H.264 encoder", "ready", f"{encoder} passed a real test encode")
        return CheckResult("H.264 encoder", "warning", "Hardware probe failed; use libx264 CPU fallback")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return CheckResult("H.264 encoder", "warning", f"Probe failed; use CPU fallback ({exc})")


def diagnostics_report(output_dir: str | os.PathLike[str] | None = None) -> dict[str, object]:
    """Structured, JSON-serializable diagnostics for support reports."""
    import platform
    checks = collect_readiness(output_dir)
    ffmpeg = _binary_check("ffmpeg")
    ffprobe = _binary_check("ffprobe")
    checks.append(probe_h264_encoder())
    try:
        from .captions import resolve_caption_font
        font = resolve_caption_font()
    except Exception:
        font = "Arial"
    return {"os": platform.platform(), "python": sys.version.split()[0],
            "ffmpeg": ffmpeg.detail, "ffprobe": ffprobe.detail,
            "whisper_available": any(c.name == "Faster-Whisper" and c.status == "ready" for c in checks),
            "font": font, "checks": [c.__dict__ if hasattr(c, "__dict__") else
            {"name": c.name, "status": c.status, "detail": c.detail} for c in checks]}
