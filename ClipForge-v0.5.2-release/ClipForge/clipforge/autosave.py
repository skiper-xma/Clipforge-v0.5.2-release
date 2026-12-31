"""Crash-recovery snapshots for ClipForge projects.

Autosaves are ordinary .clipforge documents written atomically by the project
serializer. A small sidecar records when the snapshot was captured.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from .project import ClipForgeProject


class AutoSaveManager:
    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path).expanduser()
        self.meta_path = self.path.with_suffix(self.path.suffix + ".meta.json")

    def exists(self) -> bool:
        return self.path.is_file()

    def save(self, project: ClipForgeProject) -> Path:
        saved = project.save(self.path)
        metadata = {"saved_at": datetime.now(timezone.utc).isoformat(),
                    "title": project.title, "format": "clipforge-autosave"}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=".autosave-meta-", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(metadata, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.meta_path)
        except Exception:
            try: os.unlink(temp)
            except FileNotFoundError: pass
            raise
        return saved

    def load(self) -> ClipForgeProject:
        return ClipForgeProject.load(self.path)

    def clear(self) -> None:
        for path in (self.path, self.meta_path):
            try: path.unlink()
            except FileNotFoundError: pass

    def saved_at(self) -> str | None:
        try:
            data = json.loads(self.meta_path.read_text(encoding="utf-8"))
            return str(data.get("saved_at")) if data.get("saved_at") else None
        except (OSError, ValueError, TypeError):
            return None


def recovery_path() -> Path:
    """Return a per-user recovery location without requiring platform packages."""
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return root / ".clipforge" / "recovery.clipforge"
