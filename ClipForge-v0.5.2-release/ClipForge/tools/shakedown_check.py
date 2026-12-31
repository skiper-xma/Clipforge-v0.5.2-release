#!/usr/bin/env python3
"""Run a local-video Shorts export and verify its media properties."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys
from fractions import Fraction
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from clipforge.export_presets import get_preset


def probe(path: Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe: raise RuntimeError("ffprobe not found on PATH")
    result = subprocess.run([exe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                            capture_output=True, text=True, timeout=30, check=True)
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--preset", default="shorts", choices=("shorts", "reels", "tiktok", "landscape", "square"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.video.is_file(): parser.error(f"Video not found: {args.video}")
    preset = get_preset(args.preset)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg: parser.error("ffmpeg not found on PATH")
    output = args.output or args.video.with_name(args.video.stem + f"_{args.preset}_check.mp4")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(args.video), "-map", "0:v:0", "-map", "0:a:0?",
           "-vf", f"scale={preset.width}:{preset.height}:force_original_aspect_ratio=decrease,pad={preset.width}:{preset.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={preset.fps},setpts=PTS-STARTPTS",
           "-af", "asetpts=PTS-STARTPTS", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(output)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, check=False)
    if result.returncode:
        print("FAIL export:", (result.stderr or "FFmpeg failed")[-1200:]); return 1
    data = probe(output); streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    vd = float(video.get("duration") or fmt.get("duration") or 0) if video else 0
    ad = float(audio.get("duration") or 0) if audio else 0
    loudness = -120.0
    if audio:
        measure = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-i", str(output), "-vn",
            "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, timeout=90, check=False)
        import re
        match = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", measure.stderr or "")
        if match: loudness = float(match.group(1))
    checks = [("Video stream", bool(video)), (f"{preset.width}x{preset.height} / preset size", bool(video and video.get("width") == preset.width and video.get("height") == preset.height)),
              ("H.264", bool(video and video.get("codec_name") == "h264")), ("yuv420p", bool(video and video.get("pix_fmt") == "yuv420p")),
              ("30 fps preset", bool(video and abs(float(Fraction(video.get("r_frame_rate", video.get("avg_frame_rate", "0/1")))) - preset.fps) < .1)),
              ("Audio stream", bool(audio)), (f"Audio not silent (mean {loudness:.1f} dB)", bool(audio and loudness > -60)), ("A/V duration <= 0.1s", bool(audio and abs(vd-ad) <= .1)),
              ("Rotation cleared", bool(video and not int((video.get("tags") or {}).get("rotate", "0"))))]
    print(f"Shakedown: {args.video} -> {output}")
    for name, ok in checks: print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in checks) else 1

if __name__ == "__main__": raise SystemExit(main())
