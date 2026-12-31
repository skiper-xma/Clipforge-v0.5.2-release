"""A lightweight, interactive timeline workspace built on the existing editor model.

This is an incremental Tk editor surface. Media processing remains in the stable
engine; this module owns only timeline presentation and editing interactions.
"""
from __future__ import annotations

import base64
import itertools
import queue
import threading
import tkinter as tk
import time
import shutil
import subprocess
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import simpledialog
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import logging

from . import __version__
from .optional_media import extract_png, waveform_peaks, BoundedFrameCache
from .captions import ellipsize_caption
from .playback import FFmpegFrameReader, PlaybackSequence
from .transcript import parse_srt, write_srt_cues, edit_word, retime_word
from .engine import load_transcript, save_transcript
from .reexport import reexport_single_clip
from .timeline_render import render_timeline
from .export_queue import ExportQueue
from .auto_clip import run_auto_clip
from .project import ClipForgeProject
from .autosave import AutoSaveManager, recovery_path
from .export_presets import PRESETS
from .media import probe_video
from .timeline import Timeline, TimelineClip, TimelineHistory, TimelineTrack
from .ui_widgets import RoundedButton, SlimScrollbar, rounded_image, BG as STUDIO_BG, PANEL as STUDIO_PANEL, SURFACE, BORDER, TEXT as STUDIO_TEXT, MUTED as STUDIO_MUTED, ACCENT as STUDIO_ACCENT

BG = STUDIO_BG
PANEL = STUDIO_PANEL
PANEL2 = "#182235"
TEXT = STUDIO_TEXT
MUTED = STUDIO_MUTED
ACCENT = STUDIO_ACCENT



class EditorWindow(tk.Toplevel):
    """Media-bin + preview + visual timeline shell with real model-backed edits."""

    def __init__(self, master: tk.Misc, initial_media: str | None = None):
        super().__init__(master)
        self.title(f"ClipForge v{__version__} | Editor")
        self.geometry("1280x800")
        self.minsize(1100, 700)
        self.configure(bg=BG)
        self.media: list[tuple[Path, float | None]] = []
        self.selected_clip: str | None = None
        self.playhead = 0.0
        self.pixels_per_second = 42.0
        self.snap_enabled = True
        self.timeline = Timeline(frame_rate=30)
        self.video_track = TimelineTrack("video-1", "video", "VIDEO 1")
        self.audio_track = TimelineTrack("audio-1", "audio", "AUDIO 1")
        self.text_track = TimelineTrack("text-1", "text", "CAPTIONS")
        for track in (self.text_track, self.video_track, self.audio_track):
            self.timeline.add_track(track)
        self.history = TimelineHistory(self.timeline)
        self._drag_origin: tuple[int, float] | None = None
        self._clip_ids = itertools.count(1)
        self._trim_state: tuple[str, str, float, float, float] | None = None
        self._scrubbing = False
        self._resume_after_scrub = False
        self._preview_job: str | None = None
        self._worker_poll_job: str | None = None
        self._play_job: str | None = None
        self._playing = False
        self._frame_reader: FFmpegFrameReader | None = None
        self._audio_process: subprocess.Popen | None = None
        self._play_clip: TimelineClip | None = None
        self._play_started_at = 0.0
        self._play_started_head = 0.0
        self._closed = False
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._preview_image = None
        self._preview_request = 0
        self._preview_worker_active = False
        self._worker_results: queue.Queue = queue.Queue()
        self._thumbnail_cache = BoundedFrameCache(max_bytes=32 * 1024 * 1024, max_items=192)
        self._waveform_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._inflight_thumbs: set[tuple] = set()
        self._inflight_waveforms: set[str] = set()
        self._worker_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ClipForgeMedia")
        self._srt_cache: dict[tuple[str, int, int], list] = {}
        import tkinter.font as tkfont
        self._pill_font = tkfont.Font(family="Segoe UI", size=7)
        self._thumb_photo_cache = OrderedDict()
        self._project_path: Path | None = None
        self._project_title = "Untitled project"
        self._export_queue = ExportQueue(render_timeline)
        self._export_dialog = None
        self._export_job_id = None
        self._build()
        self._draw_timeline()
        self._autosave_manager = AutoSaveManager(recovery_path())
        self._autosave_job = None
        self._offer_recovery()
        self._schedule_autosave()
        self.bind_all("<space>", lambda _e: self._toggle_play(), add="+")
        self.bind_all("<s>", lambda _e: self._split(), add="+")
        self.bind_all("<Delete>", lambda _e: self._delete(), add="+")
        self.bind_all("<BackSpace>", lambda _e: self._delete(), add="+")
        self.bind_all("<Control-z>", lambda _e: self._undo(), add="+")
        self.bind_all("<Control-y>", lambda _e: self._redo(), add="+")
        self.bind_all("<Left>", lambda _e: self._step_frame(-1), add="+")
        self.bind_all("<Right>", lambda _e: self._step_frame(1), add="+")
        self.bind_all("<j>", lambda _e: self._step_frame(-1), add="+")
        self.bind_all("<k>", lambda _e: self._stop_playback() if self._playing else None, add="+")
        self.bind_all("<l>", lambda _e: self._toggle_play() if not self._playing else None, add="+")
        self.bind_all("<n>", lambda _e: self._toggle_snap(), add="+")
        if initial_media:
            self.add_media(Path(initial_media))

    def _build(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Editor.TFrame", background=BG, borderwidth=0)
        style.configure("Panel.TFrame", background=PANEL, borderwidth=0)
        style.configure("Editor.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI", 9, "bold"))
        style.configure("Editor.Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Dark.Horizontal.TScrollbar", troughcolor=SURFACE, background="#334155", bordercolor=SURFACE, arrowcolor=MUTED, width=7)

        self.configure(bg=BG)
        top = tk.Frame(self, bg=BG, padx=16, pady=10)
        top.pack(fill="x")
        brand = tk.Frame(top, bg=BG)
        brand.pack(side="left")
        mark = tk.Canvas(brand, width=28, height=28, bg=BG, highlightthickness=0)
        mark.pack(side="left", padx=(0, 8))
        mark.create_oval(2, 2, 26, 26, fill="#1D3155", outline="#5B8DEF", width=1)
        mark.create_text(14, 14, text="C", fill="#DCE9FF", font=("Segoe UI", 13, "bold"))
        tk.Label(brand, text="ClipForge", bg=BG, fg=TEXT, font=("Segoe UI", 18, "bold")).pack(side="left")
        tk.Label(brand, text="  STUDIO", bg=BG, fg="#64748B", font=("Segoe UI", 8, "bold")).pack(side="left", pady=(7,0))
        actions = tk.Frame(top, bg=BG)
        actions.pack(side="right")
        self._toolbar_actions = []
        toolbar_items = (("+ Media", self._browse), ("✨ Auto-Clip", self._auto_clip_dialog),
                         ("Undo", self._undo), ("Redo", self._redo), ("Split", self._split), ("Delete", self._delete))
        for label, command in toolbar_items:
            button = RoundedButton(actions, label, command, height=32, padx=6, font=("Segoe UI", 8, "bold"))
            button.pack(side="left", padx=2)
            self._toolbar_actions.append(button)
        tk.Frame(actions, bg="#334155", width=1, height=22).pack(side="left", padx=6)
        for label, command in (("Save", self._save_project), ("Open", self._open_project), ("New", self._new_project)):
            button = RoundedButton(actions, label, command, height=32, padx=6, font=("Segoe UI", 8, "bold"))
            button.pack(side="left", padx=2)
            self._toolbar_actions.append(button)
        self.bind("<Configure>", self._responsive_toolbar, add="+")

        body = tk.PanedWindow(self, orient="horizontal", bg=BG, bd=0, sashwidth=4, sashpad=0,
                              sashrelief="flat", opaqueresize=True, relief="flat", showhandle=False)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        left = tk.Frame(body, bg=PANEL, padx=11, pady=14, width=240, highlightthickness=1, highlightbackground=BORDER)
        center = tk.Frame(body, bg=PANEL, padx=14, pady=13, highlightthickness=1, highlightbackground=BORDER)
        right = tk.Frame(body, bg=PANEL, padx=12, pady=14, width=250, highlightthickness=1, highlightbackground=BORDER)
        body.add(left, minsize=240, width=240, stretch="never")
        body.add(center, minsize=500, stretch="always")
        body.add(right, minsize=250, width=250, stretch="never")

        self._section(left, "MEDIA BIN")
        tk.Label(left, text="Your source library", bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(5, 10))
        list_wrap = tk.Frame(left, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
        list_wrap.pack(fill="both", expand=True)
        self.media_cards_host = tk.Frame(list_wrap, bg=SURFACE)
        self.media_cards_host.pack(fill="both", expand=True, padx=6, pady=6)
        # Retain the historical listbox API for scripts and integrations; the
        # visible media cards are the primary interaction surface.
        self.media_list = tk.Listbox(list_wrap, height=1)
        self._selected_media_index: int | None = None
        RoundedButton(left, "＋  Add to timeline", self._add_selected, accent=True, height=40, radius=20).pack(fill="x", pady=(12,0))

        self._section(center, "PREVIEW")
        preview_shell = tk.Frame(center, bg="#070B12", highlightthickness=1, highlightbackground=BORDER, padx=8, pady=8)
        preview_shell.pack(fill="both", expand=True, pady=(8, 9))
        self.preview = tk.Canvas(preview_shell, bg="#070B12", highlightthickness=0, height=320, bd=0)
        self.preview.pack(fill="both", expand=True)
        self.preview.create_text(400, 130, text="CLIPFORGE PREVIEW", fill="#64748B", font=("Segoe UI", 17, "bold"), tags="placeholder")
        self.preview.create_text(400, 165, text="Select a clip to inspect its source and timing", fill="#475569", font=("Segoe UI", 9), tags="placeholder")
        controls = tk.Frame(center, bg=PANEL)
        controls.pack(fill="x")
        RoundedButton(controls, "◀ Frame", lambda: self._step_frame(-1), height=34).pack(side="left")
        self.play_button = RoundedButton(controls, "▶  Play", self._toggle_play, accent=True, radius=18, height=38, padx=18)
        self.play_button.pack(side="left", padx=8)
        RoundedButton(controls, "Frame ▶", lambda: self._step_frame(1), height=34).pack(side="left")
        RoundedButton(controls, "To start", self._to_start, height=34).pack(side="left", padx=8)
        RoundedButton(controls, "Transcript", self._open_transcript_editor, height=34).pack(side="left", padx=3)
        RoundedButton(controls, "Export", self._export_timeline, accent=True, height=34).pack(side="left", padx=3)
        self.time_label = tk.Label(controls, text="00:00.00 / 00:00.00", bg="#0D131D", fg="#CBD5E1", padx=12, pady=7,
                                   font=("Consolas", 9), highlightthickness=1, highlightbackground=BORDER)
        self.time_label.pack(side="right")

        self._section(center, "TIMELINE")
        timeline_shell = tk.Frame(center, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
        timeline_shell.pack(fill="both", expand=True, pady=(7,0))
        self.timeline_canvas = tk.Canvas(timeline_shell, bg=SURFACE, height=292, highlightthickness=0, bd=0, xscrollincrement=20)
        xbar = SlimScrollbar(timeline_shell, self.timeline_canvas.xview, orient="horizontal", thickness=8)
        self.timeline_canvas.configure(xscrollcommand=xbar.set)
        self.timeline_canvas.pack(fill="both", expand=True)
        xbar.pack(fill="x", padx=5, pady=(0, 3))
        self.timeline_canvas.bind("<Button-1>", self._timeline_click)
        self.timeline_canvas.bind("<Double-Button-1>", lambda _e: self._open_transcript_editor())
        self.timeline_canvas.bind("<B1-Motion>", self._timeline_drag)
        self.timeline_canvas.bind("<ButtonRelease-1>", self._timeline_release)
        self.timeline_canvas.bind("<MouseWheel>", self._zoom)
        self.timeline_canvas.bind("<Button-4>", lambda e: self._zoom_step(1))
        self.timeline_canvas.bind("<Button-5>", lambda e: self._zoom_step(-1))
        self._worker_poll_job = self.after(100, self._poll_workers)
        self.preview.bind("<Configure>", lambda _e: self._render_preview())

        self._section(right, "INSPECTOR")
        inspector_shell = tk.Frame(right, bg=PANEL)
        inspector_shell.pack(fill="both", expand=True, pady=(8, 8))
        self.inspector_canvas = tk.Canvas(inspector_shell, bg=PANEL, highlightthickness=0, bd=0)
        self.inspector_scroll = ttk.Scrollbar(inspector_shell, orient="vertical", command=self.inspector_canvas.yview, style="Dark.Horizontal.TScrollbar")
        self.inspector_canvas.configure(yscrollcommand=self.inspector_scroll.set)
        self.inspector_canvas.pack(side="left", fill="both", expand=True)
        self.inspector_scroll.pack(side="right", fill="y")
        self.inspector_content = tk.Frame(self.inspector_canvas, bg=PANEL)
        self._inspector_window = self.inspector_canvas.create_window((0,0), window=self.inspector_content, anchor="nw")
        self.inspector_content.bind("<Configure>", lambda _e: self.inspector_canvas.configure(scrollregion=self.inspector_canvas.bbox("all")))
        self.inspector_canvas.bind("<Configure>", lambda e: self.inspector_canvas.itemconfigure(self._inspector_window, width=e.width))
        self.inspector = self.inspector_content  # compatibility alias for existing integrations
        self._update_inspector()
        self._section(right, "EDITING NOTES")
        tk.Label(right, text="Drag clips to reposition\nTrim from either edge\nClick empty space to seek\nUndo / redo timeline edits", bg=PANEL, fg=MUTED,
                 justify="left", anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(6,0))

    @staticmethod
    def _section(parent, title):
        tk.Label(parent, text=title, bg=PANEL, fg="#64748B", font=("Segoe UI", 8, "bold")).pack(anchor="w")

    def _responsive_toolbar(self, event):
        # The toolbar uses compact labels and fixed button padding so all actions
        # remain visible at the supported 1280px studio width.
        return

    def _browse(self) -> None:
        paths = filedialog.askopenfilenames(parent=self, title="Import media", filetypes=[
            ("Video and audio", "*.mp4 *.mov *.mkv *.webm *.m4v *.avi *.wav *.mp3 *.m4a"),
            ("Video files", "*.mp4 *.mov *.mkv *.webm *.m4v *.avi"),
            ("Audio files", "*.wav *.mp3 *.m4a"), ("All files", "*.*")])
        for path in paths:
            self.add_media(Path(path))

    def add_media(self, path: Path) -> None:
        path = path.expanduser().resolve()
        if not path.is_file() or any(existing == path for existing, _ in self.media):
            return
        try:
            info = probe_video(path)
            duration = info.duration_seconds
        except OSError as exc:
            messagebox.showerror("Import failed", str(exc), parent=self)
            return
        self.media.append((path, duration))
        self.media_list.insert("end", path.name)
        self._render_media_cards()
        if len(self.media) == 1:
            self._select_media(0)

    def _render_media_cards(self) -> None:
        for child in self.media_cards_host.winfo_children(): child.destroy()
        for index, (path, duration) in enumerate(self.media):
            try:
                info = probe_video(path)
                resolution = f"{info.width}×{info.height}" if info.width and info.height else "Audio"
            except OSError:
                resolution = "Media"
            kind = "♫" if path.suffix.lower() in {".wav", ".mp3", ".m4a"} else "▣"
            card = tk.Frame(self.media_cards_host, bg="#172235" if index == self._selected_media_index else SURFACE,
                            highlightthickness=1, highlightbackground="#34517A" if index == self._selected_media_index else BORDER,
                            padx=9, pady=7, cursor="hand2")
            card.pack(fill="x", pady=3)
            filename = path.name if len(path.name) <= 29 else path.name[:26] + "…"
            name = tk.Label(card, text=f"{kind}  {filename}", bg=card.cget("bg"), fg=TEXT,
                            font=("Segoe UI", 9, "bold"), anchor="w", justify="left", wraplength=205)
            name.pack(fill="x")
            meta = tk.Label(card, text=f"{self._format_time(duration or 0)}  ·  {resolution}", bg=card.cget("bg"),
                            fg=MUTED, font=("Consolas", 8), anchor="w")
            meta.pack(fill="x", pady=(3, 0))
            for widget in (card, name, meta):
                widget.bind("<Button-1>", lambda _e, i=index: self._select_media(i))
                widget.bind("<Double-Button-1>", lambda _e, i=index: (self._select_media(i), self._add_selected()))

    def _select_media(self, index: int) -> None:
        if 0 <= index < len(self.media):
            self._selected_media_index = index
            try: self.media_list.selection_clear(0, "end"); self.media_list.selection_set(index)
            except tk.TclError: pass
            self._render_media_cards()

    def _add_selected(self) -> None:
        selection = self.media_list.curselection()
        if selection: self._selected_media_index = int(selection[0])
        if self._selected_media_index is None or self._selected_media_index >= len(self.media):
            return
        path, duration = self.media[self._selected_media_index]
        clip_duration = duration if duration and duration > 0 else 30.0
        if path.suffix.lower() in {".wav", ".mp3", ".m4a"}:
            audio = TimelineClip(f"audio-{next(self._clip_ids)}", str(path), 0.0, clip_duration,
                                 self.timeline.duration, self.audio_track.id, "audio", path.name)
            self.history.perform(self.audio_track.add, audio)
            self._request_waveform(audio)
            self.selected_clip = audio.id
            self._draw_timeline(); self._update_inspector()
            return
        clip = TimelineClip(f"clip-{next(self._clip_ids)}", str(path), 0.0,
                            clip_duration, self.timeline.duration, self.video_track.id, "video", path.name)
        self.history.perform(self.video_track.add, clip)
        # Keep an editable audio companion so the timeline can display its waveform.
        audio = TimelineClip(f"audio-{next(self._clip_ids)}", str(path), 0.0, clip_duration,
                             self.timeline.duration - clip_duration, self.audio_track.id, "audio", path.name)
        self.history.perform(self.audio_track.add, audio)
        self._request_waveform(audio)
        self.selected_clip = clip.id
        self._draw_timeline(); self._update_inspector(); self._render_preview()

    def _all_clips(self):
        return [clip for track in self.timeline.tracks for clip in track.clips]

    def _cached_srt(self, sidecar: Path):
        try:
            stat = sidecar.stat(); key = (str(sidecar), stat.st_mtime_ns, stat.st_size)
            cached = self._srt_cache.get(key)
            if cached is not None: return cached
            cues = parse_srt(sidecar.read_text(encoding="utf-8"))
            self._srt_cache = {k: v for k, v in self._srt_cache.items() if k[0] != str(sidecar)}
            self._srt_cache[key] = cues
            return cues
        except (OSError, ValueError) as exc:
            logging.getLogger(__name__).debug("Could not read caption sidecar %s: %s", sidecar, exc)
            return []

    def _draw_timeline(self) -> None:
        c = self.timeline_canvas
        c._rounded_refs = []
        c.delete("all")
        width = max(900, int((self.timeline.duration + 20) * self.pixels_per_second))
        c.configure(scrollregion=(0, 0, width, 292))
        for second in range(int(width / self.pixels_per_second) + 1):
            x = 88 + second * self.pixels_per_second
            c.create_line(x, 24, x, 270, fill="#182333")
            if second % 5 == 0:
                c.create_text(x + 3, 11, text=f"{second//60:02d}:{second%60:02d}", anchor="w", fill="#64748B", font=("Consolas", 8))
        rows = {"text": 42, "video": 125, "audio": 208}
        colors = {"video": ("#253B6E", "#60A5FA"), "audio": ("#16423A", "#34D399"), "text": ("#3B245E", "#C084FC")}
        self._thumb_refs = []
        self._caption_hit_map = {}
        for track in self.timeline.tracks:
            y = rows[track.kind]
            c.create_text(8, y + 26, text=track.name, anchor="w", fill="#94A3B8", font=("Segoe UI", 8, "bold"))
            c.create_line(82, y + 65, width, y + 65, fill="#1E293B")
            for clip in track.clips:
                if clip.kind == "text":
                    # Caption clips are represented by their individual timed pills below.
                    continue
                x1 = 88 + clip.timeline_start * self.pixels_per_second
                x2 = x1 + clip.duration * self.pixels_per_second
                body, edge = colors[clip.kind]
                selected = clip.id == self.selected_clip
                body_item = rounded_image(c, x1, y + 18, x2, y + 59, fill=body, outline="#93C5FD" if selected else edge,
                                          radius=7, width=2 if selected else 1)
                c.addtag_withtag("clip", body_item); c.addtag_withtag(clip.id, body_item)
                # A dedicated compact header keeps the clip name clear of waveform/thumbnail detail.
                header_item = rounded_image(c, x1 + 2, y + 3, max(x1 + 30, x2 - 2), y + 17,
                                            fill="#182A48" if clip.kind == "video" else ("#12342E" if clip.kind == "audio" else "#2C1B45"),
                                            outline="#182A48", radius=5, width=0)
                c.addtag_withtag("clip", header_item); c.addtag_withtag(clip.id, header_item)
                c.create_text(x1 + 7, y + 10, text=clip.label[:22], anchor="w", fill="#E2E8F0",
                              font=("Segoe UI", 8, "bold"), tags=("clip", clip.id))
                c.create_line(x1 + 2, y + 22, x1 + 2, y + 55, fill=edge, width=3, tags=("clip", clip.id))
                c.create_line(x2 - 2, y + 22, x2 - 2, y + 55, fill=edge, width=3, tags=("clip", clip.id))
                if clip.kind == "audio":
                    peaks = self._waveform_cache.get(clip.source, [])
                    if peaks:
                        span = max(1, int(x2 - x1 - 10))
                        stride = max(1, len(peaks) // span)
                        for index in range(min(span, len(peaks))):
                            peak = peaks[min(len(peaks)-1, index*stride)]
                            half = max(2, int(peak * 17))
                            bx = x1 + 5 + (index / max(1, min(span, len(peaks))-1)) * max(1, x2-x1-10)
                            c.create_line(bx, y + 39 - half, bx, y + 39 + half,
                                          fill="#6EE7B7" if index % 3 else "#34D399", width=2,
                                          tags=("clip", clip.id))
                elif clip.kind == "video" and clip.duration * self.pixels_per_second > 95:
                    count = min(12, max(2, int((clip.duration * self.pixels_per_second) // 60) + 1))
                    for index in range(count):
                        stamp = clip.source_in + clip.duration * index / max(1, count-1)
                        cached = self._thumbnail_cache.get((clip.source, int(stamp * 10) / 10))
                        if not cached:
                            # Subtle navy fallback with filmstrip ticks, never an empty block.
                            tx = x1 + 5 + index * max(1, (x2-x1-10)/count)
                            c.create_rectangle(tx, y + 25, min(x2-4, tx+30), y+51, fill="#1A2B49", outline="#29466F", tags=("clip", clip.id))
                            c.create_line(tx+3, y+24, tx+3, y+22, fill="#6092D8", tags=("clip", clip.id))
                            c.create_line(tx+10, y+24, tx+10, y+22, fill="#6092D8", tags=("clip", clip.id))
                            c.create_line(tx+17, y+24, tx+17, y+22, fill="#6092D8", tags=("clip", clip.id))
                            c.create_line(tx+3, y+52, tx+3, y+54, fill="#6092D8", tags=("clip", clip.id))
                            c.create_line(tx+10, y+52, tx+10, y+54, fill="#6092D8", tags=("clip", clip.id))
                            c.create_line(tx+17, y+52, tx+17, y+54, fill="#6092D8", tags=("clip", clip.id))
                            continue
                        try:
                            stamp_key = int(stamp * 10) / 10
                            photo_key = (clip.source, stamp_key)
                            thumb = self._thumb_photo_cache.get(photo_key)
                            if thumb is None:
                                thumb = tk.PhotoImage(data=base64.b64encode(cached)).subsample(2, 2).zoom(3, 2)
                                self._thumb_photo_cache[photo_key] = thumb
                                while len(self._thumb_photo_cache) > 96:
                                    self._thumb_photo_cache.popitem(last=False)
                            else:
                                self._thumb_photo_cache.move_to_end(photo_key)
                            self._thumb_refs.append(thumb)
                            c.create_image(x1 + 5 + index * max(1, (x2-x1-10)/count), y + 23,
                                           image=thumb, anchor="nw", tags=("clip", clip.id))
                        except tk.TclError as exc:
                            logging.getLogger(__name__).debug("Could not draw cached thumbnail: %s", exc)
        # Purple caption pills are driven by explicit CAPTIONS clips (and legacy SRT sidecars).
        caption_items = []
        for track in self.timeline.tracks:
            for clip in track.clips:
                sidecar = (Path(clip.source) if clip.kind == "text" else Path(clip.source).with_suffix(".srt"))
                if clip.kind == "text":
                    try:
                        for cue in self._cached_srt(sidecar):
                            caption_items.append((clip, cue.start, cue.end, cue.text, clip.source_in))
                    except (OSError, ValueError): pass
                elif clip.kind == "video" and sidecar.is_file():
                    try:
                        for cue in self._cached_srt(sidecar):
                            caption_items.append((clip, cue.start, cue.end, cue.text, clip.source_in))
                    except (OSError, ValueError): pass
        pill_font = self._pill_font
        for clip, cue_start, cue_end, cue_text, source_in in caption_items:
            start = max(cue_start, source_in) - source_in + clip.timeline_start
            end = min(cue_end, clip.source_out) - source_in + clip.timeline_start
            if end <= start: continue
            cx1, cx2 = 88 + start*self.pixels_per_second, 88 + end*self.pixels_per_second
            cue_tag = f"captioncue-{clip.id}-{len(self._caption_hit_map)}"
            self._caption_hit_map[cue_tag] = start
            right = max(cx1+8, cx2)
            cue_item = rounded_image(c, cx1, 45, right, 63, fill="#3B245E", outline="#C084FC", radius=6, width=1)
            c.addtag_withtag("captioncue", cue_item); c.addtag_withtag(cue_tag, cue_item)
            available = max(0, right-cx1-10)
            label = ellipsize_caption(cue_text, available, pill_font.measure)
            c.create_text(cx1+5, 54, text=label, anchor="w", width=available,
                          fill="#E9D5FF", font=pill_font, tags=("captioncue", cue_tag))
        px = 88 + self.playhead * self.pixels_per_second
        c.create_line(px, 22, px, 286, fill="#F59E0B", width=2, tags="playhead")
        c.create_polygon(px-6, 22, px+6, 22, px, 31, fill="#F59E0B", outline="#FCD34D", tags="playhead")
        self._update_time_label()

    def _snap_time(self, value: float, clip_id: str | None = None) -> float:
        if not self.snap_enabled:
            return value
        targets = [self.playhead]
        for item in self._all_clips():
            if item.id != clip_id:
                targets.extend((item.timeline_start, item.timeline_end))
        nearest = min(targets, key=lambda target: abs(target-value))
        return nearest if abs(nearest-value) <= 0.14 else value

    def _toggle_snap(self) -> None:
        self.snap_enabled = not self.snap_enabled
        self.title(f"ClipForge v{__version__} | Editor | Snap {'ON' if self.snap_enabled else 'OFF'}")

    def _timeline_click(self, event) -> None:
        x = self.timeline_canvas.canvasx(event.x)
        items = self.timeline_canvas.find_overlapping(x, self.timeline_canvas.canvasy(event.y), x, self.timeline_canvas.canvasy(event.y))
        clip_ids = {clip.id for clip in self._all_clips()}
        cue_tag = next((tag for item in reversed(items) for tag in self.timeline_canvas.gettags(item) if tag in getattr(self, "_caption_hit_map", {})), None)
        if cue_tag:
            self.playhead = self._caption_hit_map[cue_tag]
            self._scrubbing = False
            self._render_preview(); self._draw_timeline(); self._update_time_label()
            return
        clip_id = next((tag for item in reversed(items) for tag in self.timeline_canvas.gettags(item) if tag in clip_ids), None)
        if clip_id and any(c.id == clip_id for c in self._all_clips()):
            self.selected_clip = clip_id
            clip = next(c for c in self._all_clips() if c.id == clip_id)
            clip_x1 = 88 + clip.timeline_start * self.pixels_per_second
            clip_x2 = 88 + clip.timeline_end * self.pixels_per_second
            if abs(x - clip_x1) <= 8:
                self._trim_state = (clip.id, "left", x, clip.source_in, clip.source_out)
            elif abs(x - clip_x2) <= 8:
                self._trim_state = (clip.id, "right", x, clip.source_in, clip.source_out)
            else:
                self._drag_origin = (x, clip.timeline_start)
            self._update_inspector(); self._request_clip_thumbnail(clip)
        else:
            self.selected_clip = None
            self._scrubbing = True
            self._resume_after_scrub = self._playing
            if self._playing:
                self._stop_playback()
            self.playhead = max(0.0, (x - 88) / self.pixels_per_second)
            self._update_time_label()
            self._render_preview()
        self._draw_timeline()

    def _timeline_drag(self, event) -> None:
        if self._scrubbing:
            x = self.timeline_canvas.canvasx(event.x)
            self.playhead = max(0.0, (x - 88) / self.pixels_per_second)
            self._update_time_label()
            self._draw_timeline(); self._render_preview()
            return
        if self._trim_state:
            clip_id, side, origin_x, old_in, old_out = self._trim_state
            clip = next((c for c in self._all_clips() if c.id == clip_id), None)
            if clip:
                delta = (self.timeline_canvas.canvasx(event.x) - origin_x) / self.pixels_per_second
                if side == "left":
                    new_in = min(old_out - 1 / self.timeline.frame_rate, max(0.0, old_in + delta))
                    if self.snap_enabled:
                        snapped_start = self._snap_time(clip.timeline_start + (new_in-old_in), clip.id)
                        new_in = min(old_out - 1 / self.timeline.frame_rate, max(0.0, old_in + snapped_start-clip.timeline_start))
                    updated = clip.__class__(clip.id, clip.source, new_in, old_out, clip.timeline_start + (new_in-old_in), clip.track_id, clip.kind, clip.label)
                else:
                    new_out = max(old_in + 1 / self.timeline.frame_rate, old_out + delta)
                    if self.snap_enabled:
                        snapped_end = self._snap_time(clip.timeline_start + new_out-old_in, clip.id)
                        new_out = max(old_in + 1 / self.timeline.frame_rate, old_out + snapped_end-(clip.timeline_start+old_out-old_in))
                    updated = clip.__class__(clip.id, clip.source, old_in, new_out, clip.timeline_start, clip.track_id, clip.kind, clip.label)
                self._preview_trim = updated
                self._draw_timeline_preview(updated)
            return
        if not self._drag_origin or not self.selected_clip:
            return
        delta = (self.timeline_canvas.canvasx(event.x) - self._drag_origin[0]) / self.pixels_per_second
        start = max(0.0, self._snap_time(self._drag_origin[1] + delta, self.selected_clip))
        clip = next((c for c in self._all_clips() if c.id == self.selected_clip), None)
        if clip:
            self.time_label.configure(text=f"Move: {self._format_time(start)}")

    def _timeline_release(self, event) -> None:
        if self._scrubbing:
            self._scrubbing = False
            resume = self._resume_after_scrub
            self._resume_after_scrub = False
            self._render_preview()
            if resume:
                self._toggle_play()
            return
        if self._trim_state:
            clip_id, side, origin_x, old_in, old_out = self._trim_state
            clip = next((c for c in self._all_clips() if c.id == clip_id), None)
            preview = getattr(self, "_preview_trim", None)
            if clip and preview and preview.id == clip_id and preview != clip:
                track = next(t for t in self.timeline.tracks if t.id == clip.track_id)
                self.history.perform(track.replace, preview)
            self._trim_state = None
            self._preview_trim = None
            self._draw_timeline(); self._update_inspector(); self._render_preview()
            return
        if self._drag_origin and self.selected_clip:
            delta = (self.timeline_canvas.canvasx(event.x) - self._drag_origin[0]) / self.pixels_per_second
            target = max(0.0, self._snap_time(self._drag_origin[1] + delta, self.selected_clip))
            track = next((t for t in self.timeline.tracks if any(c.id == self.selected_clip for c in t.clips)), None)
            if track and abs(target - self._drag_origin[1]) > 0.04:
                try:
                    self.history.move(track.id, self.selected_clip, self.timeline.snap(target))
                except ValueError as exc:
                    messagebox.showwarning("Cannot move clip", str(exc), parent=self)
            self._drag_origin = None
            self._draw_timeline(); self._update_inspector(); self._render_preview()

    def _split(self) -> None:
        if not self.selected_clip:
            return
        track = next((t for t in self.timeline.tracks if any(c.id == self.selected_clip for c in t.clips)), None)
        if not track:
            return
        try:
            left, right = self.history.split(track.id, self.selected_clip, self.timeline.snap(self.playhead))
            self.selected_clip = right.id
            self._draw_timeline(); self._update_inspector()
        except ValueError as exc:
            messagebox.showinfo("Cannot split here", str(exc), parent=self)

    def _delete(self) -> None:
        if not self.selected_clip:
            return
        track = next((t for t in self.timeline.tracks if any(c.id == self.selected_clip for c in t.clips)), None)
        if track:
            self.history.remove(track.id, self.selected_clip)
            self.selected_clip = None
            self._draw_timeline(); self._update_inspector()

    def _sync_track_refs(self) -> None:
        by_id = {track.id: track for track in self.timeline.tracks}
        def ensure(track_id: str, kind: str, label: str):
            if track_id in by_id and by_id[track_id].kind == kind: return by_id[track_id]
            existing = next((track for track in self.timeline.tracks if track.kind == kind), None)
            if existing: return existing
            candidate = track_id; suffix = 2
            while candidate in by_id:
                candidate = f"{track_id}-{suffix}"; suffix += 1
            created = TimelineTrack(candidate, kind, label)
            self.timeline.add_track(created); by_id[candidate] = created
            return created
        self.video_track = ensure("video-1", "video", "VIDEO 1")
        self.audio_track = ensure("audio-1", "audio", "AUDIO 1")
        self.text_track = ensure("text-1", "text", "CAPTIONS")

    def _undo(self) -> None:
        if self.history.undo():
            self._sync_track_refs()
            self.selected_clip = None
            self._draw_timeline(); self._update_inspector()

    def _redo(self) -> None:
        if self.history.redo():
            self._sync_track_refs()
            self.selected_clip = None
            self._draw_timeline(); self._update_inspector()

    def _to_start(self) -> None:
        if self._playing: self._stop_playback()
        self.playhead = 0.0; self._update_time_label(); self._draw_timeline(); self._render_preview()

    def _zoom(self, event) -> None:
        self._zoom_step(1 if event.delta > 0 else -1)

    def _draw_timeline_preview(self, clip) -> None:
        self._draw_timeline()
        x1 = 88 + clip.timeline_start * self.pixels_per_second
        x2 = 88 + clip.timeline_end * self.pixels_per_second
        y = 98 if clip.kind == "video" else 154
        self.timeline_canvas.create_rectangle(x1, y, x2, y + 34, outline="#ffdf8a", width=3, dash=(3, 2))

    def _request_waveform(self, clip) -> None:
        source = clip.source
        if source in self._waveform_cache or source in self._inflight_waveforms: return
        self._inflight_waveforms.add(source)
        def work():
            try: self._worker_results.put(("waveform", source, waveform_peaks(source, normalize=True)))
            except Exception as exc: self._worker_results.put(("error", "Waveform", str(exc)))
            finally: self._worker_results.put(("waveform_done", source, None))
        self._worker_pool.submit(work)

    def _request_clip_thumbnail(self, clip) -> None:
        count = min(12, max(2, int((clip.duration * self.pixels_per_second) // 60) + 1))
        times = [clip.source_in + clip.duration * index / max(1, count-1) for index in range(count)]
        keys = [(clip.source, int(value * 10) / 10) for value in times]
        missing = [(key, value) for key, value in zip(keys, times) if key not in self._thumbnail_cache and key not in self._inflight_thumbs]
        if not missing: return
        self._inflight_thumbs.update(key for key, _ in missing)
        def work():
            try:
                from .optional_media import extract_png_batch
                for stamp, payload in extract_png_batch(clip.source, [v for _, v in missing], width=160):
                    key = (clip.source, int(stamp * 10) / 10)
                    self._worker_results.put(("thumb", key, payload))
            except Exception as exc:
                logging.getLogger(__name__).debug("Thumbnail batch failed for %s: %s", clip.source, exc)
            finally:
                self._worker_results.put(("thumb_done", tuple(k for k, _ in missing), None))
        self._worker_pool.submit(work)

    def _render_preview(self) -> None:
        self._preview_request += 1
        request_id = self._preview_request
        clips = [c for c in self._all_clips() if c.kind == "video" and c.timeline_start <= self.playhead < c.timeline_end]
        if not clips:
            self.preview.delete("frame")
            self.preview.create_text(max(100, self.preview.winfo_width()//2), max(80, self.preview.winfo_height()//2),
                                     text="No video at playhead", fill="#71839b", tags="frame")
            return
        clip = clips[0]; source_time = clip.source_in + self.playhead - clip.timeline_start
        if self._preview_worker_active:
            return
        if self._preview_job:
            try: self.after_cancel(self._preview_job)
            except tk.TclError: pass
        def launch():
            self._preview_worker_active = True
            def work():
                try: payload = extract_png(clip.source, source_time, width=1100); self._worker_results.put(("preview", request_id, payload))
                except Exception as exc: self._worker_results.put(("preview_error", request_id, str(exc)))
            threading.Thread(target=work, daemon=True).start()
        self._preview_job = self.after(90, launch)

    def _poll_workers(self) -> None:
        redraw_timeline = False
        try:
            while True:
                kind, key, payload = self._worker_results.get_nowait()
                if kind == "preview":
                    self._preview_worker_active = False
                    if key == self._preview_request:
                        try:
                            self._preview_image = tk.PhotoImage(data=base64.b64encode(payload))
                            self.preview.delete("frame")
                            self.preview.create_image(self.preview.winfo_width()//2, self.preview.winfo_height()//2,
                                                      image=self._preview_image, anchor="center", tags="frame")
                        except tk.TclError: pass
                    else:
                        self._render_preview()
                elif kind == "preview_error":
                    self._preview_worker_active = False
                    if key == self._preview_request:
                        self.preview.delete("frame")
                        self.preview.create_text(self.preview.winfo_width()//2, self.preview.winfo_height()//2,
                                                 text=str(payload)[:180], fill="#d99a8e", tags="frame")
                    else: self._render_preview()
                elif kind == "thumb":
                    self._thumbnail_cache[key] = payload
                    redraw_timeline = True
                elif kind == "thumb_done":
                    self._inflight_thumbs.difference_update(key)
                elif kind == "waveform_done":
                    self._inflight_waveforms.discard(key)
                elif kind == "waveform":
                    self._waveform_cache[key] = payload
                    self._waveform_cache.move_to_end(key)
                    while len(self._waveform_cache) > 64: self._waveform_cache.popitem(last=False)
                    redraw_timeline = True
                elif kind == "autoclip_progress":
                    ui=getattr(self,"_autoclip_ui",None)
                    if ui:
                        win,status,bar,_burn,_face=ui
                        if win.winfo_exists(): status.set(payload[0]); bar['value']=payload[1]*100
                elif kind == "autoclip_done":
                    ui=getattr(self,"_autoclip_ui",None)
                    if ui:
                        win,status,bar,burn,face=ui
                        self._apply_auto_clip(payload[0],burn.get(),face.get())
                        count=sum(1 for t in self.timeline.tracks if t.kind=='video' for c in t.clips if c.id.startswith('autoclip-'))
                        status.set(f"Added {count} AI clips + captions"); bar['value']=100
                        self.after(1200,win.destroy)
                elif kind == "autoclip_error":
                    ui=getattr(self,"_autoclip_ui",None)
                    if ui:
                        win,status,bar,_burn,_face=ui
                        status.set('Auto-Clip failed')
                        messagebox.showerror('AI Auto-Clip',str(payload),parent=win)
                elif kind == "error":
                    self.preview.delete("frame")
                    self.preview.create_text(self.preview.winfo_width()//2, self.preview.winfo_height()//2,
                                             text=str(payload)[:180], fill="#d99a8e", tags="frame")
        except queue.Empty: pass
        if redraw_timeline:
            self._draw_timeline()
        try: self._worker_poll_job = self.after(100, self._poll_workers)
        except tk.TclError: return

    def _start_playback_clip(self, clip: TimelineClip, source_time: float) -> bool:
        """Start one clip's persistent video decoder and optional audio process."""
        self._close_playback_segment()
        try:
            self._frame_reader = FFmpegFrameReader(clip.source, start=source_time,
                                                   fps=self.timeline.frame_rate)
            self._frame_reader.start_reader()
        except Exception as exc:
            self._frame_reader = None
            messagebox.showerror("Playback unavailable", str(exc), parent=self)
            return False
        ffplay = shutil.which("ffplay")
        if ffplay:
            try:
                self._audio_process = subprocess.Popen(
                    [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet", "-ss", f"{source_time:.3f}",
                     "-t", f"{max(0.05, clip.source_out-source_time):.3f}", clip.source],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self._audio_process = None
        self._play_clip = clip
        return True

    def _close_playback_segment(self) -> None:
        if self._frame_reader:
            self._frame_reader.close()
            self._frame_reader = None
        if self._audio_process and self._audio_process.poll() is None:
            self._audio_process.terminate()
            try:
                self._audio_process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self._audio_process.kill()
                self._audio_process.wait()
        self._audio_process = None
        self._play_clip = None

    def _toggle_play(self) -> None:
        if self._playing:
            self._stop_playback()
            return
        sequence = PlaybackSequence(self._all_clips())
        clip = sequence.at(self.playhead)
        if clip is None:
            clip = sequence.next_after(self.playhead)
            if clip is not None:
                self.playhead = clip.timeline_start
        if clip is None:
            self.play_button.configure_text("▶  Play")
            return
        source_time = clip.source_in + self.playhead - clip.timeline_start
        if not self._start_playback_clip(clip, source_time):
            return
        self._playing = True
        self._play_started_at = time.monotonic()
        self._play_started_head = self.playhead
        self.play_button.configure_text("Ⅱ  Pause")
        self._play_tick()

    def _stop_playback(self) -> None:
        self._playing = False
        self.play_button.configure_text("▶  Play")
        if self._play_job:
            try: self.after_cancel(self._play_job)
            except tk.TclError: pass
            self._play_job = None
        self._close_playback_segment()

    def _play_tick(self) -> None:
        if not self._playing or self._closed:
            return
        elapsed = time.monotonic() - self._play_started_at
        self.playhead = self._play_started_head + elapsed
        clip = self._play_clip
        if clip is None or self.playhead >= clip.timeline_end:
            sequence = PlaybackSequence(self._all_clips())
            next_clip = sequence.following(clip) if clip else sequence.next_after(self.playhead)
            if next_clip is None:
                self.playhead = min(self.playhead, self.timeline.duration)
                self._update_time_label(); self._draw_timeline(); self._render_preview()
                self._stop_playback()
                return
            # Gaps are treated as intentional edit pauses: advance to the next
            # clip boundary, then restart one decoder for that clip (not per frame).
            self.playhead = max(self.playhead, next_clip.timeline_start)
            self._play_started_head = self.playhead
            self._play_started_at = time.monotonic()
            if not self._start_playback_clip(next_clip, next_clip.source_in):
                self._stop_playback(); return
            clip = self._play_clip
        reader = self._frame_reader
        if reader:
            frame = reader.get_frame()
            if frame:
                try:
                    ppm = f"P6\n{reader.width} {reader.height}\n255\n".encode("ascii") + frame
                    self._preview_image = tk.PhotoImage(data=base64.b64encode(ppm), format="PPM")
                    self.preview.delete("frame")
                    self.preview.create_image(self.preview.winfo_width()//2, self.preview.winfo_height()//2,
                                              image=self._preview_image, anchor="center", tags="frame")
                except tk.TclError:
                    pass
            elif reader.eof:
                # The monotonic clock is authoritative. Give the decoder a
                # small grace window before treating an early EOF as a stop.
                if clip and self.playhead + 0.15 < clip.timeline_end:
                    self._play_job = self.after(15, self._play_tick)
                    return
        self._update_time_label()
        self._draw_timeline()
        self._play_job = self.after(15, self._play_tick)

    def _auto_clip_dialog(self) -> None:
        source = None
        if self._selected_media_index is not None and 0 <= self._selected_media_index < len(self.media):
            source = self.media[self._selected_media_index][0]
        elif self.media:
            source = self.media[0][0]
        if source is None:
            messagebox.showinfo("AI Auto-Clip", "Import a video into the Media Bin first.", parent=self); return
        win = tk.Toplevel(self); win.title("✨ AI Auto-Clip"); win.configure(bg=PANEL)
        win.geometry("440x570"); win.resizable(False, False); win.transient(self); win.grab_set()
        tk.Label(win,text="AI AUTO-CLIP",bg=PANEL,fg=TEXT,font=("Segoe UI",15,"bold")).pack(anchor="w",padx=20,pady=(18,3))
        tk.Label(win,text=source.name,bg=PANEL,fg=MUTED,font=("Segoe UI",9)).pack(anchor="w",padx=20,pady=(0,12))
        form=tk.Frame(win,bg=PANEL); form.pack(fill="x",padx=20)
        def field(label, default):
            row=tk.Frame(form,bg=PANEL); row.pack(fill="x",pady=4)
            tk.Label(row,text=label,bg=PANEL,fg=TEXT,width=19,anchor="w").pack(side="left")
            var=tk.StringVar(value=str(default)); ent=tk.Entry(row,textvariable=var,bg="#0D131D",fg=TEXT,insertbackground=TEXT,relief="flat",width=19); ent.pack(side="right",ipady=5)
            return var
        prompt=field("Find moments about", "")
        count=field("Number of clips", "5"); minimum=field("Min duration (sec)", "12"); maximum=field("Max duration (sec)", "45")
        model=field("Whisper model", "base")
        device=field("Device (cpu/cuda/hybrid)", "cpu")
        semantic=field("Local semantic model", "")
        preset=field("Caption preset", "Clean")
        trim=tk.BooleanVar(value=True); burn=tk.BooleanVar(value=True); face=tk.BooleanVar(value=False)
        for label,var in (("Trim long silences & fillers",trim),("Burn captions on export",burn),("Smart face framing (optional)",face)):
            tk.Checkbutton(win,text=label,variable=var,bg=PANEL,fg=TEXT,selectcolor="#0D131D",activebackground=PANEL,activeforeground=TEXT).pack(anchor="w",padx=22,pady=2)
        status=tk.StringVar(value="Ready when you are.")
        tk.Label(win,textvariable=status,bg=PANEL,fg="#93C5FD",font=("Segoe UI",9)).pack(anchor="w",padx=20,pady=(14,4))
        bar=ttk.Progressbar(win,mode="determinate",maximum=100); bar.pack(fill="x",padx=20,pady=(0,14))
        start_btn=RoundedButton(win,"✨  Generate AI Clips",height=40,accent=True,radius=20)
        start_btn.pack(fill="x",padx=20,pady=(0,16))
        def start():
            try:
                opts=dict(count=int(count.get()),min_len=float(minimum.get()),max_len=float(maximum.get()),prompt=prompt.get(),trim_silence=trim.get(),preset=preset.get())
                selected_model=model.get(); selected_device=device.get(); selected_semantic=semantic.get().strip() or None
                if opts['count']<1 or opts['count']>10 or opts['min_len']<=0 or opts['max_len']<opts['min_len']: raise ValueError('Use 1–10 clips and valid duration limits.')
            except ValueError as exc: messagebox.showerror('Invalid settings',str(exc),parent=win); return
            start_btn.configure_text('Analyzing locally…'); start_btn.command=None
            def worker():
                try:
                    result=run_auto_clip(source,model=selected_model,device=selected_device,semantic_model=selected_semantic,**opts,
                        progress=lambda stage,value:self._worker_results.put(('autoclip_progress',None,(stage,value))))
                    self._worker_results.put(('autoclip_done',None,result))
                except Exception as exc: self._worker_results.put(('autoclip_error',None,str(exc)))
            threading.Thread(target=worker,daemon=True).start()
        start_btn.command=start
        win.bind('<Escape>',lambda _e:win.destroy())
        self._autoclip_ui=(win,status,bar,burn,face)

    def _apply_auto_clip(self, generated: Timeline, burn: bool, smart_reframe: bool = False) -> None:
        old_tracks=self.timeline.tracks
        def replace():
            self.timeline.tracks=generated.tracks
        self.history.perform(replace)
        self._sync_track_refs(); self.selected_clip=None; self.playhead=0.0
        source_path = next((Path(c.source) for c in self._all_clips() if c.kind == "video"), None)
        if source_path is not None:
            self.add_media(source_path)
        for clip in self._all_clips():
            if clip.kind == 'audio' and clip.source not in self._waveform_cache:
                self._request_waveform(clip)
            elif clip.kind == 'video':
                self._request_clip_thumbnail(clip)
        self._draw_timeline(); self._render_preview(); self._update_inspector()
        self._auto_burn_captions=burn
        self._auto_smart_reframe=smart_reframe

    def _export_timeline(self) -> None:
        if not any(track.kind == "video" and track.clips for track in self.timeline.tracks):
            messagebox.showinfo("Export", "Add a video clip to the timeline before exporting.", parent=self)
            return
        output = filedialog.asksaveasfilename(parent=self, title="Export timeline",
            defaultextension=".mp4", initialfile="ClipForge-export.mp4",
            filetypes=[("MP4 video", "*.mp4")])
        if not output:
            return
        win = tk.Toplevel(self)
        win.title("ClipForge | Export Queue")
        win.configure(bg=PANEL)
        win.geometry("460x250")
        win.resizable(False, False)
        win.transient(self)
        tk.Label(win, text="EXPORT PROFILE", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=18, pady=(17, 5))
        tk.Label(win, text=Path(output).name, bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=18)
        labels = [preset.label for preset in PRESETS.values()]
        selected = tk.StringVar(value=PRESETS["shorts"].label)
        profile = ttk.Combobox(win, textvariable=selected, values=labels, state="readonly", width=42)
        profile.pack(fill="x", padx=18, pady=(12, 8))
        status = tk.StringVar(value="Choose a destination profile, then start the local render.")
        tk.Label(win, textvariable=status, bg=PANEL, fg="#9FB5D5",
                 font=("Segoe UI", 9), wraplength=420, justify="left").pack(anchor="w", padx=18, pady=(2, 8))
        bar = ttk.Progressbar(win, mode="indeterminate", length=420)
        bar.pack(padx=18, fill="x")
        controls = tk.Frame(win, bg=PANEL); controls.pack(fill="x", padx=18, pady=14)
        cancel = RoundedButton(controls, "Close", win.destroy, height=30)
        cancel.pack(side="right")
        start = RoundedButton(controls, "Start Export", lambda: self._start_export_job(output, selected.get(), win, status, bar, cancel, start), accent=True, height=30)
        start.pack(side="right", padx=(0, 8))
        self._export_dialog = (win, status, bar, cancel)

    def _start_export_job(self, output, preset_label, win, status, bar, cancel, start) -> None:
        if self._export_job_id is not None:
            return
        preset = next((item for item in PRESETS.values() if item.label == preset_label), None)
        if preset is None:
            messagebox.showerror("Export profile", "Choose a valid export profile.", parent=win)
            return
        try:
            preset.validate()
            start.command = None
            start.configure_text("Queued")
            status.set(f"Queued · {preset.width}×{preset.height} · {preset.fps} fps")
            bar.start(12)
            cancel.command = lambda: self._cancel_export_job()
            cancel.configure_text("Cancel export")
            job = self._export_queue.submit(self.timeline, output, width=preset.width, height=preset.height,
                transition="cut", burn_captions=getattr(self, "_auto_burn_captions", True),
                smart_reframe=getattr(self, "_auto_smart_reframe", False))
            self._export_job_id = job.id
        except Exception as exc:
            bar.stop(); messagebox.showerror("Export failed", str(exc), parent=win)
            return
        self._poll_export_status()

    def _cancel_export_job(self) -> None:
        if self._export_job_id:
            self._export_queue.cancel(self._export_job_id)

    def _poll_export_status(self) -> None:
        ui = self._export_dialog
        if not ui:
            return
        win, status, bar, cancel = ui
        if not win.winfo_exists():
            self._export_dialog = None; return
        job = next((item for item in self._export_queue.snapshot() if item.id == self._export_job_id), None)
        if job:
            status.set(job.message)
            if job.status in {"completed", "failed", "cancelled"}:
                bar.stop(); cancel.command = None; cancel.configure_text("Finished")
                if job.status == "completed":
                    status.set("Export complete · ready to share")
                elif job.status == "failed":
                    status.set("Export failed")
                    messagebox.showerror("Export failed", job.error or "Unknown rendering error", parent=win)
                else:
                    status.set("Export cancelled")
                self._export_job_id = None
                return
        self.after(180, self._poll_export_status)

    def _open_transcript_editor(self) -> None:
        """Edit timed SRT cues for the selected source clip and re-render it."""
        clip = next((c for c in self._all_clips() if c.id == self.selected_clip and c.kind == "video"), None)
        if clip is None:
            messagebox.showinfo("Transcript editor", "Select a video clip on the timeline first.", parent=self)
            return
        window = tk.Toplevel(self)
        window.title("ClipForge | Transcript & Captions")
        window.configure(bg=PANEL)
        window.geometry("720x540")
        window.transient(self)
        tk.Label(window, text="TIMED CAPTION CUES", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(window, text="Edit SRT timestamps and text. Cue timing is preserved during re-export.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 10))
        editor = tk.Text(window, bg="#0D131D", fg=TEXT, insertbackground=TEXT,
                         relief="flat", bd=0, padx=12, pady=10, wrap="word",
                         font=("Consolas", 10), undo=True)
        editor.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        sidecar = Path(clip.source).with_suffix(".srt")
        if sidecar.is_file():
            try: editor.insert("1.0", sidecar.read_text(encoding="utf-8"))
            except OSError: pass
        footer = tk.Frame(window, bg=PANEL)
        footer.pack(fill="x", padx=16, pady=(0, 14))
        def get_cues():
            raw = editor.get("1.0", "end-1c").strip()
            cues = parse_srt(raw, offset=clip.source_in)
            if not cues:
                raise ValueError("Add at least one valid SRT cue before saving or rendering.")
            if any(cue.start < clip.source_in or cue.end > clip.source_out for cue in cues):
                raise ValueError("Every cue must fit inside the selected clip's source range.")
            return cues
        def save_cues():
            try:
                cues = get_cues()
                write_srt_cues(cues, clip.source_in, clip.source_out, sidecar)
                messagebox.showinfo("Transcript saved", f"Saved {len(cues)} timed cues to {sidecar.name}.", parent=window)
            except Exception as exc:
                messagebox.showerror("Invalid transcript", str(exc), parent=window)
        def render_clip():
            try:
                cues = get_cues()
                output = filedialog.asksaveasfilename(parent=window, defaultextension=".mp4",
                    initialfile=f"{Path(clip.source).stem}-edited.mp4", filetypes=[("MP4 video", "*.mp4")])
                if not output: return
                reexport_single_clip(clip.source, clip.source_in, clip.source_out, output, " ",
                    width=1080, height=1920, caption_format="srt", caption_cues=cues,
                    burn_captions=True, encoder="auto")
                messagebox.showinfo("Re-export complete", f"Rendered edited clip to:\n{output}", parent=window)
            except Exception as exc:
                messagebox.showerror("Re-export failed", str(exc), parent=window)
        def open_word_timing():
            json_path = filedialog.askopenfilename(parent=window, title="Open word-timed transcript",
                filetypes=[("ClipForge transcript JSON", "*.json"), ("JSON", "*.json")])
            if not json_path: return
            try:
                segments = load_transcript(Path(json_path))
                word_rows = [(si, wi, word) for si, segment in enumerate(segments)
                             if segment.start < clip.source_out and segment.end > clip.source_in
                             for wi, word in enumerate(segment.words)]
                if not word_rows:
                    raise ValueError("This transcript contains no word-level timings for the selected clip.")
                word_window = tk.Toplevel(window)
                word_window.title("ClipForge | Word Timing")
                word_window.configure(bg=PANEL)
                word_window.geometry("640x500")
                tk.Label(word_window, text="WORD-LEVEL TRANSCRIPT", bg=PANEL, fg=TEXT,
                         font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 6))
                listing = tk.Listbox(word_window, bg="#0D131D", fg=TEXT, selectbackground="#253B6E",
                                     relief="flat", font=("Consolas", 9), activestyle="none")
                listing.pack(fill="both", expand=True, padx=14, pady=6)
                def refresh_words():
                    listing.delete(0, "end")
                    for si, wi, word in word_rows:
                        current = segments[si].words[wi]
                        listing.insert("end", f"{current.start:8.3f}  {current.end:8.3f}   {current.word}")
                def selected():
                    selection = listing.curselection()
                    if not selection: raise ValueError("Select a word first.")
                    return word_rows[int(selection[0])]
                def change_word():
                    try:
                        si, wi, _ = selected()
                        old = segments[si].words[wi].word
                        value = simpledialog.askstring("Replace word", "New word:", initialvalue=old, parent=word_window)
                        if value is None: return
                        segments[si] = edit_word(segments[si], wi, value)
                        refresh_words()
                    except Exception as exc: messagebox.showerror("Word edit", str(exc), parent=word_window)
                def change_timing():
                    try:
                        si, wi, _ = selected()
                        current = segments[si].words[wi]
                        value = simpledialog.askstring("Retiming", "Enter absolute source times: start,end",
                            initialvalue=f"{current.start:.3f},{current.end:.3f}", parent=word_window)
                        if value is None: return
                        parts = [float(item.strip()) for item in value.split(",", 1)]
                        if len(parts) != 2: raise ValueError("Enter start,end in seconds.")
                        segments[si] = retime_word(segments[si], wi, parts[0], parts[1])
                        refresh_words()
                    except Exception as exc: messagebox.showerror("Word timing", str(exc), parent=word_window)
                def save_words():
                    try:
                        save_transcript(segments, Path(json_path), source=Path(clip.source))
                        messagebox.showinfo("Saved", "Word-level transcript saved.", parent=word_window)
                    except Exception as exc: messagebox.showerror("Save failed", str(exc), parent=word_window)
                word_actions = tk.Frame(word_window, bg=PANEL); word_actions.pack(fill="x", padx=14, pady=(4, 12))
                RoundedButton(word_actions, "Replace word", change_word, height=32).pack(side="left")
                RoundedButton(word_actions, "Adjust timing", change_timing, height=32).pack(side="left", padx=7)
                RoundedButton(word_actions, "Save JSON", save_words, accent=True, height=32).pack(side="right")
                refresh_words()
            except Exception as exc:
                messagebox.showerror("Transcript unavailable", str(exc), parent=window)
        RoundedButton(footer, "Word timing…", open_word_timing, height=34).pack(side="left")
        RoundedButton(footer, "Save SRT", save_cues, height=34).pack(side="left", padx=7)
        RoundedButton(footer, "Re-render clip", render_clip, accent=True, height=34).pack(side="right")

    def _cancel_after_jobs(self) -> None:
        for job_name in ("_preview_job", "_play_job", "_worker_poll_job", "_autosave_job"):
            job = getattr(self, job_name, None)
            if job:
                try: self.after_cancel(job)
                except tk.TclError: pass
                setattr(self, job_name, None)

    def destroy(self) -> None:
        """Cancel callbacks, media workers and export work on every teardown path."""
        self._closed = True
        self._cancel_after_jobs()
        if hasattr(self, "_stop_playback") and hasattr(self, "play_button"):
            try: self._stop_playback()
            except tk.TclError: pass
        if hasattr(self, "_export_queue"):
            try: self._export_queue.close(cancel_pending=True)
            except Exception: pass
        if hasattr(self, "_worker_pool"):
            self._worker_pool.shutdown(wait=False, cancel_futures=True)
        try: super().destroy()
        except tk.TclError: pass

    def _on_close(self) -> None:
        try:
            self._autosave_manager.save(self._project_snapshot())
        except (OSError, ValueError, AttributeError):
            pass
        self._closed = True
        self._cancel_after_jobs()
        self._stop_playback()
        self.destroy()

    def _step_frame(self, direction: int) -> None:
        if self._playing: self._stop_playback()
        self.playhead = max(0.0, self.playhead + direction / self.timeline.frame_rate)
        self._update_time_label(); self._draw_timeline(); self._render_preview()

    def _project_snapshot(self) -> ClipForgeProject:
        return ClipForgeProject(title=self._project_title, timeline=self.timeline,
                                media_paths=[str(p) for p, _ in self.media])

    def _schedule_autosave(self) -> None:
        if not self._closed:
            self._autosave_job = self.after(60_000, self._autosave_tick)

    def _autosave_tick(self) -> None:
        self._autosave_job = None
        if self._closed:
            return
        try:
            manager = self._autosave_manager
            if self._project_path is not None:
                manager = AutoSaveManager(self._project_path.with_suffix(self._project_path.suffix + ".autosave"))
            manager.save(self._project_snapshot())
            self._autosave_manager = manager
        except (OSError, ValueError):
            # Autosave must never interrupt editing; the next interval retries.
            pass
        self._schedule_autosave()

    def _offer_recovery(self) -> None:
        manager = self._autosave_manager
        if not manager.exists():
            return
        try:
            recovered = manager.load()
        except (OSError, ValueError):
            manager.clear()
            return
        stamp = manager.saved_at()
        detail = f"\nLast autosaved: {stamp}" if stamp else ""
        if not messagebox.askyesno("Recover previous session?",
                f"A recoverable ClipForge session was found for ‘{recovered.title}’.{detail}\n\nRestore it?", parent=self):
            manager.clear()
            return
        self.timeline = recovered.timeline
        self.history = TimelineHistory(self.timeline)
        self._project_title = recovered.title
        self._sync_track_refs()
        for raw in recovered.media_paths:
            path = Path(raw)
            if path.is_file():
                self.add_media(path)
        self.selected_clip = None
        self.playhead = 0.0
        self._draw_timeline(); self._update_inspector(); self._render_preview()

    def _new_project(self) -> None:
        if not messagebox.askyesno("New project", "Start a new project? Unsaved changes will be lost.", parent=self): return
        self.timeline = Timeline(frame_rate=30)
        self.text_track = TimelineTrack("text-1", "text", "CAPTIONS")
        self.video_track = TimelineTrack("video-1", "video", "VIDEO 1")
        self.audio_track = TimelineTrack("audio-1", "audio", "AUDIO 1")
        for track in (self.text_track, self.video_track, self.audio_track): self.timeline.add_track(track)
        self.history = TimelineHistory(self.timeline); self.media.clear(); self.media_list.delete(0, "end"); self._selected_media_index = None; self._render_media_cards()
        self.selected_clip = None; self.playhead = 0; self._project_path = None; self._autosave_manager.clear(); self._autosave_manager = AutoSaveManager(recovery_path()); self._draw_timeline(); self._update_inspector(); self._render_preview()

    def _save_project(self) -> None:
        path = self._project_path or filedialog.asksaveasfilename(parent=self, defaultextension=".clipforge", filetypes=[("ClipForge project", "*.clipforge")])
        if not path: return
        project = self._project_snapshot()
        try:
            project.save(path); self._project_path = Path(path)
            self._autosave_manager.clear()
            self._autosave_manager = AutoSaveManager(recovery_path())
        except (OSError, ValueError) as exc: messagebox.showerror("Save failed", str(exc), parent=self)

    def _open_project(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("ClipForge project", "*.clipforge *.json")])
        if not path: return
        try: project = ClipForgeProject.load(path)
        except (OSError, ValueError) as exc: messagebox.showerror("Open failed", str(exc), parent=self); return
        self._autosave_manager.clear()
        self._autosave_manager = AutoSaveManager(recovery_path())
        self.timeline = project.timeline; self.history = TimelineHistory(self.timeline)
        self._project_title = project.title; self._project_path = Path(path)
        self._sync_track_refs(); self.media.clear(); self.media_list.delete(0, "end"); self._selected_media_index = None; self._render_media_cards()
        for raw in project.media_paths:
            p = Path(raw)
            if p.is_file(): self.add_media(p)
        self.selected_clip = None; self.playhead = 0.0
        # Ensure future clip IDs remain unique after loading.
        used = {c.id for c in self._all_clips()}; index = 1
        while f"clip-{index}" in used: index += 1
        self._clip_ids = itertools.count(index)
        self._draw_timeline(); self._update_inspector(); self._render_preview()

    def _zoom_step(self, direction: int) -> None:
        self.pixels_per_second = min(120.0, max(12.0, self.pixels_per_second * (1.1 if direction > 0 else 0.9)))
        self._draw_timeline()

    def _update_inspector(self) -> None:
        for child in self.inspector_content.winfo_children():
            child.destroy()
        clip = next((c for c in self._all_clips() if c.id == self.selected_clip), None)
        if not clip:
            tk.Label(self.inspector_content, text="Nothing selected", bg=PANEL, fg=TEXT,
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(4,6))
            tk.Label(self.inspector_content, text="Choose a clip on the timeline to inspect its source and timing.",
                     bg=PANEL, fg=MUTED, wraplength=205, justify="left", font=("Segoe UI",9)).pack(anchor="w")
            return
        tk.Label(self.inspector_content, text=clip.label, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 11, "bold"), wraplength=205, justify="left").pack(anchor="w", pady=(0,9))
        values = (("SOURCE", Path(clip.source).name), ("START", self._format_time(clip.timeline_start)),
                  ("IN / OUT", f"{self._format_time(clip.source_in)}  /  {self._format_time(clip.source_out)}"),
                  ("DURATION", self._format_time(clip.duration)), ("TRACK", clip.track_id.upper()))
        for title, value in values:
            card = tk.Frame(self.inspector_content, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER, padx=10, pady=8)
            card.pack(fill="x", pady=4)
            tk.Label(card, text=title, bg=SURFACE, fg="#64748B", font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=value, bg=SURFACE, fg="#E2E8F0", font=("Consolas", 9),
                     wraplength=195, justify="left").pack(anchor="w", pady=(3,0))
        if clip.kind == "audio":
            track = next((item for item in self.timeline.tracks if item.id == clip.track_id), None)
            if track:
                audio_card = tk.Frame(self.inspector_content, bg=SURFACE, highlightthickness=1,
                                      highlightbackground=BORDER, padx=10, pady=8)
                audio_card.pack(fill="x", pady=4)
                tk.Label(audio_card, text="AUDIO MIX", bg=SURFACE, fg="#64748B",
                         font=("Segoe UI", 8, "bold")).pack(anchor="w")
                muted = tk.BooleanVar(value=track.muted)
                tk.Checkbutton(audio_card, text="Mute track", variable=muted, command=lambda t=track, v=muted: self._set_track_mute(t, v.get()),
                               bg=SURFACE, fg=TEXT, selectcolor="#0D131D", activebackground=SURFACE,
                               activeforeground=TEXT).pack(anchor="w")
                tk.Label(audio_card, text="Track gain", bg=SURFACE, fg=MUTED,
                         font=("Segoe UI", 8)).pack(anchor="w")
                gain = tk.DoubleVar(value=track.gain)
                tk.Scale(audio_card, from_=0, to=2, resolution=.05, orient="horizontal", variable=gain,
                         command=lambda value, t=track: self._set_track_gain(t, value),
                         bg=SURFACE, fg=TEXT, troughcolor="#263449", highlightthickness=0,
                         activebackground=ACCENT, showvalue=True, length=190).pack(fill="x")
        self.inspector_canvas.configure(scrollregion=self.inspector_canvas.bbox("all"))

    def _set_track_mute(self, track: TimelineTrack, muted: bool) -> None:
        track.muted = bool(muted)
        self._draw_timeline()

    def _set_track_gain(self, track: TimelineTrack, gain: str | float) -> None:
        track.gain = max(0.0, min(2.0, float(gain)))

    def _update_time_label(self) -> None:
        if hasattr(self, "time_label"):
            self.time_label.configure(text=f"{self._format_time(self.playhead)} / {self._format_time(self.timeline.duration)}")

    @staticmethod
    def _format_time(seconds: float) -> str:
        minutes, seconds = divmod(max(0, seconds), 60)
        return f"{int(minutes):02d}:{seconds:05.2f}"
