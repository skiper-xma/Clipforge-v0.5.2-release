"""Optional face-center detection for future smart reframing.

OpenCV is used only when installed and a usable Haar cascade is available.
A missing detector returns None, leaving existing center-crop/blur-fill intact.
"""
from __future__ import annotations

from pathlib import Path
from statistics import median

try:  # Optional OpenCV runtime
    import cv2  # type: ignore
except ImportError:  # pragma: no cover
    cv2 = None


def face_center(image_path: str | Path) -> tuple[float, float] | None:
    """Return the largest detected face center normalized to [0, 1], or None."""
    if cv2 is None:
        return None
    try:
        image = cv2.imread(str(image_path))
        if image is None:
            return None
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        detector = cv2.CascadeClassifier(str(cascade_path))
        if detector.empty():
            return None
        faces = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24))
        if len(faces) == 0:
            return None
        x, y, width, height = max(faces, key=lambda box: int(box[2]) * int(box[3]))
        image_h, image_w = gray.shape[:2]
        return ((float(x) + float(width) / 2) / image_w,
                (float(y) + float(height) / 2) / image_h)
    except Exception:
        return None


def smooth_centers(centers: list[tuple[float, float]], radius: int = 1) -> list[tuple[float, float]]:
    """Median-smooth normalized face centers, ignoring malformed samples."""
    valid = [(min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y))))
             for x, y in centers if 0.0 <= float(x) <= 1.0 and 0.0 <= float(y) <= 1.0]
    if len(valid) <= 2:
        return valid
    result = []
    for index in range(len(valid)):
        window = valid[max(0, index-radius):min(len(valid), index+radius+1)]
        result.append((median(p[0] for p in window), median(p[1] for p in window)))
    return result


def clamp_crop_origin(center: float, crop_size: int, source_size: int) -> int:
    """Place a crop around a normalized center without crossing source bounds."""
    crop_size = min(max(1, int(crop_size)), max(1, int(source_size)))
    return int(round(min(max(0.0, center * source_size - crop_size / 2), source_size - crop_size)))


def crop_trajectory_expression(centers: list[tuple[float, float]], *, source_width: int,
                               source_height: int, crop_width: int, crop_height: int,
                               duration: float) -> tuple[str, str] | None:
    """Build FFmpeg time expressions for a smoothed, bounds-clamped crop path."""
    smoothed = smooth_centers(centers)
    if not smoothed or duration <= 0:
        return None
    crop_width = min(crop_width, source_width); crop_height = min(crop_height, source_height)
    xs = [clamp_crop_origin(x, crop_width, source_width) for x, _ in smoothed]
    ys = [clamp_crop_origin(y, crop_height, source_height) for _, y in smoothed]
    if len(xs) == 1:
        return str(xs[0]), str(ys[0])
    def expression(values: list[int]) -> str:
        parts = []
        for index in range(len(values)-1):
            t0 = duration * index / (len(values)-1)
            t1 = duration * (index+1) / (len(values)-1)
            slope = (values[index+1]-values[index]) / max(1e-6, t1-t0)
            linear = f"({values[index]}+({slope:.5f})*(t-{t0:.5f}))"
            parts.append((t1, linear))
        result = str(values[-1])
        for t1, linear in reversed(parts):
            result = f"if(lt(t\\,{t1:.5f})\\,{linear}\\,{result})"
        return result
    return expression(xs), expression(ys)
