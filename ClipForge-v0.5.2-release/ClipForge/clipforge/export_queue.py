"""Threaded, local export queue with cooperative FFmpeg cancellation."""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
import uuid
from typing import Any, Callable


@dataclass(slots=True)
class ExportJob:
    id: str
    output: str
    status: str = "queued"
    message: str = "Waiting"
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    _cancel: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def cancellable(self) -> bool:
        return self.status in {"queued", "running"}


class ExportQueue:
    """Serial export queue; callbacks execute on its worker thread."""

    def __init__(self, renderer: Callable[..., Any]):
        self._renderer = renderer
        self._jobs: list[ExportJob] = []
        self._payloads: dict[str, tuple[Any, dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="ClipForgeExportQueue", daemon=True)
        self._thread.start()

    def submit(self, timeline: Any, output: str, **options: Any) -> ExportJob:
        from copy import deepcopy
        snapshot = deepcopy(timeline)
        job = ExportJob(uuid.uuid4().hex[:12], str(output))
        with self._lock:
            if self._closed:
                raise RuntimeError("Export queue is closed")
            self._jobs.append(job)
            self._payloads[job.id] = (snapshot, dict(options))
        self._wake.set()
        return job


    def snapshot(self) -> list[ExportJob]:
        with self._lock:
            return [ExportJob(j.id, j.output, j.status, j.message, j.created_at,
                              j.started_at, j.finished_at, j.error, j._cancel) for j in self._jobs]

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = next((item for item in self._jobs if item.id == job_id), None)
            if job is None or not job.cancellable:
                return False
            job._cancel.set()
            if job.status == "queued":
                job.status = "cancelled"
                job.message = "Cancelled before rendering"
                job.finished_at = time.time()
                self._payloads.pop(job.id, None)
        self._wake.set()
        return True

    def close(self, *, cancel_pending: bool = True) -> None:
        with self._lock:
            self._closed = True
            if cancel_pending:
                for job in self._jobs:
                    if job.cancellable:
                        job._cancel.set()
        self._wake.set()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while True:
            self._wake.wait(0.25)
            self._wake.clear()
            while True:
                with self._lock:
                    job = next((j for j in self._jobs if j.status == "queued"), None)
                    if job is None:
                        if self._closed:
                            return
                        break
                    payload = self._payloads.pop(job.id, None)
                    if payload is None or job._cancel.is_set():
                        job.status = "cancelled"
                        job.message = "Cancelled before rendering"
                        job.finished_at = time.time()
                        continue
                    job.status = "running"
                    job.message = "Rendering locally…"
                    job.started_at = time.time()
                timeline, options = payload
                try:
                    self._renderer(timeline, job.output, cancel_event=job._cancel, **options)
                    with self._lock:
                        if job._cancel.is_set():
                            job.status = "cancelled"
                            job.message = "Export cancelled"
                        else:
                            job.status = "completed"
                            job.message = "Export complete"
                except Exception as exc:
                    with self._lock:
                        job.status = "cancelled" if job._cancel.is_set() else "failed"
                        job.message = "Export cancelled" if job._cancel.is_set() else "Export failed"
                        job.error = None if job._cancel.is_set() else str(exc)
                finally:
                    with self._lock:
                        job.finished_at = time.time()
