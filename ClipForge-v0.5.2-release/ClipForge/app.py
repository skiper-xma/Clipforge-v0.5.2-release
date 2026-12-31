"""ClipForge desktop interface. Standard-library Tkinter UI; processing stays local."""
from __future__ import annotations

import importlib.util
import csv
import time
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from clipforge import __version__
from clipforge.media import probe_video
from clipforge.diagnostics import collect_readiness
from clipforge.processes import process_group_options, terminate_process_tree
from clipforge.project import ClipForgeProject

ROOT = Path(__file__).resolve().parent
BG = "#101722"
PANEL = "#182332"
PANEL_ALT = "#1D2B3D"
TEXT = "#EAF1FA"
MUTED = "#9EADBF"
ACCENT = "#4F8CFF"
ACCENT_HOVER = "#70A2FF"
BORDER = "#2B3B50"


class ClipForgeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"ClipForge v{__version__} | AI Clip Studio")
        self.geometry("960x740")
        self.minsize(820, 500)
        self.configure(bg=BG)

        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.process: subprocess.Popen[str] | None = None
        self._process_lock = threading.Lock()
        self.cancel_requested = False
        self._closing = False
        self._progress_started_at = 0.0
        self._progress_last_fraction = 0.0
        self._clip_entries: list[dict[str, str]] = []
        self._metadata_request_id = 0
        self._onboarding_status_var: tk.StringVar | None = None
        self._onboarding_check_running = False
        self.current_project_path: Path | None = None
        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar(value=str(ROOT / "output"))
        self.model_var = tk.StringVar(value="tiny")
        self.device_var = tk.StringVar(value="cpu")
        self.preset_var = tk.StringVar(value="Balanced")
        self.resolution_var = tk.StringVar(value="720p · Recommended")
        self.ratio_var = tk.StringVar(value="9:16 · Vertical")
        self.clips_var = tk.IntVar(value=5)
        self.min_var = tk.IntVar(value=20)
        self.max_var = tk.IntVar(value=45)
        self.step_var = tk.StringVar(value="")
        self.prompt_var = tk.StringVar(value="")
        self.captions_var = tk.BooleanVar(value=False)
        self.caption_format_var = tk.StringVar(value="ASS · animated")
        self.caption_preset_var = tk.StringVar(value="Bold Pop")
        self.audio_normalize_var = tk.BooleanVar(value=False)
        self.reuse_transcript_var = tk.BooleanVar(value=True)
        self.framing_var = tk.StringVar(value="Center crop")
        self.status_var = tk.StringVar(value="Ready when you are")
        self.video_info_var = tk.StringVar(value="No video selected")
        self._after_jobs: set[str] = set()
        self._single_export_active = False
        self._configure_styles()
        self._build()
        self._install_shortcuts()
        self._schedule_after(120, self._poll_events)
        self._schedule_after(250, self._check_ffmpeg)
        self._schedule_after(400, self._refresh_clip_list)
        self._schedule_after(700, self._show_guide_if_needed)

    def _schedule_after(self, delay: int, callback, *args):
        holder: dict[str, str] = {}
        def invoke() -> None:
            job = holder.get("id")
            if job: self._after_jobs.discard(job)
            try:
                if self.winfo_exists(): callback(*args)
            except tk.TclError:
                return
        job = self.after(delay, invoke)
        holder["id"] = job
        self._after_jobs.add(job)
        return job

    def destroy(self) -> None:
        for job in tuple(getattr(self, "_after_jobs", ())):
            try: self.after_cancel(job)
            except tk.TclError: pass
        if hasattr(self, "_after_jobs"):
            self._after_jobs.clear()
        super().destroy()

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("Inner.TFrame", background=PANEL_ALT)
        style.configure("TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 25, "bold"))
        style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10))
        style.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI", 12, "bold"))
        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 8), background=PANEL_ALT, foreground=TEXT, bordercolor=BORDER)
        style.map("TButton", background=[("active", "#293B52"), ("disabled", "#202B38")], foreground=[("disabled", "#748397")])
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), padding=(18, 10), background=ACCENT, foreground="white", bordercolor=ACCENT)
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("disabled", "#33445D")], foreground=[("disabled", "#9EADBF")])
        style.configure("TEntry", fieldbackground="#0F1824", foreground=TEXT, insertcolor=TEXT, bordercolor=BORDER, padding=7)
        style.configure("TCombobox", fieldbackground="#0F1824", foreground=TEXT, background=PANEL_ALT, arrowcolor=TEXT, padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", "#0F1824")], foreground=[("readonly", TEXT)])
        style.configure("TSpinbox", fieldbackground="#0F1824", foreground=TEXT, arrowcolor=TEXT, padding=5)
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT, font=("Segoe UI", 10))
        style.map("TCheckbutton", background=[("active", PANEL)], foreground=[("active", TEXT)])
        style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#0F1824", bordercolor="#0F1824", lightcolor=ACCENT, darkcolor=ACCENT)

    def _card(self, parent: tk.Widget, title: str, number: str) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        ttk.Label(card, text=f"{number}   {title}", style="Section.TLabel").pack(anchor="w", pady=(0, 12))
        return card

    def _build(self) -> None:
        outer = ttk.Frame(self, padding=(22, 18, 22, 16))
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 16))
        brand = ttk.Frame(header)
        brand.pack(side="left", fill="x", expand=True)
        ttk.Label(brand, text="ClipForge", style="Title.TLabel").pack(anchor="w")
        ttk.Label(brand, text="AI CLIP STUDIO  ·  LOCAL-FIRST VIDEO WORKFLOW", style="Subtitle.TLabel").pack(anchor="w", pady=(2, 0))
        self.local_badge = tk.Label(header, text="●  ON-DEVICE WORKFLOW", bg="#17372F", fg="#8CE0B9", font=("Segoe UI", 8, "bold"), padx=11, pady=7)
        self.local_badge.pack(side="right", anchor="n", pady=7)
        ttk.Button(header, text="Open editor ↗", command=self._open_editor).pack(side="right", padx=(0, 10), pady=5)
        ttk.Button(header, text="Quick start guide", command=self._show_first_run_guide).pack(side="right", padx=(0, 10), pady=5)

        content_shell = ttk.Frame(outer)
        content_shell.pack(fill="both", expand=True)
        content_canvas = tk.Canvas(content_shell, bg=BG, highlightthickness=0, borderwidth=0)
        content_scrollbar = ttk.Scrollbar(content_shell, orient="vertical", command=content_canvas.yview)
        content_canvas.configure(yscrollcommand=content_scrollbar.set)
        content_scrollbar.pack(side="right", fill="y")
        content_canvas.pack(side="left", fill="both", expand=True)
        content = ttk.Frame(content_canvas)
        content_window = content_canvas.create_window((0, 0), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: content_canvas.configure(scrollregion=content_canvas.bbox("all")))
        content_canvas.bind("<Configure>", lambda event: content_canvas.itemconfigure(content_window, width=event.width))
        content_canvas.bind_all("<MouseWheel>", lambda event: content_canvas.yview_scroll(int(-event.delta / 120), "units"))
        left = ttk.Frame(content, width=540)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        right = ttk.Frame(content, width=300)
        right.pack(side="right", fill="both", expand=False)
        right.pack_propagate(False)

        source = self._card(left, "Choose your source", "01")
        source.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(source, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.input_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self._browse_video).pack(side="left", padx=(8, 0))
        ttk.Label(source, textvariable=self.video_info_var, style="Muted.TLabel").pack(anchor="w", pady=(8, 0))
        ttk.Label(source, text="Choose footage you own or have permission to edit.", style="Muted.TLabel").pack(anchor="w", pady=(4, 0))

        settings = self._card(left, "Clip recipe", "02")
        settings.pack(fill="x", pady=(0, 10))
        preset_row = ttk.Frame(settings, style="Card.TFrame")
        preset_row.pack(fill="x", pady=(0, 12))
        ttk.Label(preset_row, text="Starting preset", style="Muted.TLabel").pack(side="left")
        preset = ttk.Combobox(preset_row, textvariable=self.preset_var, values=("Fast · older PC", "Balanced", "Higher quality"), state="readonly", width=20)
        preset.pack(side="right")
        preset.bind("<<ComboboxSelected>>", self._apply_preset)

        grid = ttk.Frame(settings, style="Card.TFrame")
        grid.pack(fill="x")
        for col in range(2):
            grid.columnconfigure(col, weight=1)
        self._field(grid, "Speech model", ttk.Combobox(grid, textvariable=self.model_var, values=("tiny", "base", "small", "medium", "large-v3", "distil-small.en"), state="readonly", width=15), 0, 0)
        self._field(grid, "Number of clips", ttk.Spinbox(grid, from_=1, to=100, textvariable=self.clips_var, width=14), 0, 1)
        self._field(grid, "Minimum length (sec)", ttk.Spinbox(grid, from_=5, to=600, textvariable=self.min_var, width=14), 1, 0)
        self._field(grid, "Maximum length (sec)", ttk.Spinbox(grid, from_=5, to=900, textvariable=self.max_var, width=14), 1, 1)
        self._field(grid, "Scan step (optional)", ttk.Entry(grid, textvariable=self.step_var, width=16), 2, 0)
        self._field(grid, "Export resolution", ttk.Combobox(grid, textvariable=self.resolution_var, values=("720p · Recommended", "1080p · High quality"), state="readonly", width=20), 2, 1)
        self._field(grid, "Find moments about (optional)", ttk.Entry(grid, textvariable=self.prompt_var, width=38), 3, 0)
        self._field(grid, "Compute device", ttk.Combobox(grid, textvariable=self.device_var, values=("cpu", "cuda", "hybrid · GPU then CPU"), state="readonly", width=22), 3, 1)
        self._field(grid, "Aspect ratio", ttk.Combobox(grid, textvariable=self.ratio_var, values=("9:16 · Vertical", "16:9 · Landscape", "1:1 · Square", "4:5 · Portrait"), state="readonly", width=22), 4, 0)
        ttk.Label(settings, text="Describe a topic or moment to prioritize. Leave blank for general highlights. Larger models can improve accuracy; large-v3 is best suited to CUDA-capable systems.", style="Muted.TLabel", wraplength=490).pack(anchor="w", pady=(10, 8))
        ttk.Checkbutton(settings, text="Burn captions into exported videos  ·  slower", variable=self.captions_var).pack(anchor="w")
        options = ttk.Frame(settings, style="Card.TFrame")
        options.pack(fill="x", pady=(7, 0))
        ttk.Label(options, text="Caption style", style="Muted.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Combobox(options, textvariable=self.caption_format_var, values=("ASS · animated", "SRT · basic"), state="readonly", width=16).grid(row=0, column=1, sticky="ew")
        ttk.Combobox(options, textvariable=self.caption_preset_var, values=("Clean", "Bold Pop", "Minimal Box", "Creator"), state="readonly", width=16).grid(row=0, column=2, sticky="ew", padx=(7, 0))
        ttk.Label(options, text="Framing", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(7, 0))
        ttk.Combobox(options, textvariable=self.framing_var, values=("Center crop", "Blur fill", "Smart face"), state="readonly", width=16).grid(row=1, column=1, sticky="ew", pady=(7, 0))
        ttk.Checkbutton(options, text="Normalize audio · -14 LUFS", variable=self.audio_normalize_var).grid(row=1, column=2, sticky="w", padx=(7, 0), pady=(7, 0))
        ttk.Checkbutton(settings, text="Reuse transcript cache when source file matches", variable=self.reuse_transcript_var).pack(anchor="w", pady=(5, 0))

        destination = self._card(left, "Export location", "03")
        destination.pack(fill="x")
        row = ttk.Frame(destination, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.output_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Choose…", command=self._browse_output).pack(side="left", padx=(8, 0))

        launch = self._card(right, "Make it happen", "04")
        launch.pack(fill="x", pady=(0, 10))
        ttk.Label(launch, text="Create short vertical clips from your video. ClipForge transcribes locally, ranks candidate moments, then exports clips for you to review.", wraplength=255).pack(anchor="w")
        self.start_button = ttk.Button(launch, text="▶   Create clips", style="Accent.TButton", command=self._start)
        self.start_button.pack(fill="x", pady=(16, 8))
        self.cancel_button = ttk.Button(launch, text="■  Cancel processing", command=self._cancel, state="disabled")
        self.cancel_button.pack(fill="x", pady=(0, 8))
        ttk.Button(launch, text="Open export folder", command=self._open_output).pack(fill="x")
        self.progress = ttk.Progressbar(launch, mode="indeterminate", style="Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(16, 6))
        ttk.Label(launch, textvariable=self.status_var, style="Muted.TLabel", wraplength=255).pack(anchor="w")

        gallery = self._card(right, "Your exported clips", "05")
        gallery.pack(fill="both", expand=True)
        ttk.Label(gallery, text="Select a clip and open it in your default video player.", style="Muted.TLabel", wraplength=255).pack(anchor="w", pady=(0, 8))
        self.clip_list = tk.Listbox(gallery, height=9, bg="#0D1520", fg=TEXT, selectbackground="#315B91",
                                    selectforeground="white", relief="flat", highlightthickness=1,
                                    highlightbackground=BORDER, font=("Segoe UI", 9), activestyle="none")
        self.clip_list.pack(fill="both", expand=True)
        self.clip_list.bind("<Double-Button-1>", lambda _event: self._open_selected_clip())
        self.clip_list.bind("<<ListboxSelect>>", lambda _event: self._show_selected_clip_details(self.clip_list.curselection()[0]) if self.clip_list.curselection() else None)
        self.clip_detail_var = tk.StringVar(value="Clip details appear here after export.")
        ttk.Label(gallery, textvariable=self.clip_detail_var, style="Muted.TLabel", wraplength=255, justify="left").pack(anchor="w", pady=(6, 0))
        ttk.Button(gallery, text="▶  Preview selected clip", command=self._open_selected_clip).pack(fill="x", pady=(9, 0))
        ttk.Button(gallery, text="Open selected SRT", command=self._open_selected_srt).pack(fill="x", pady=(6, 0))
        ttk.Button(gallery, text="Edit caption & re-render clip", command=self._edit_selected_caption).pack(fill="x", pady=(6, 0))
        ttk.Button(gallery, text="Refresh clip list", command=self._refresh_clip_list).pack(fill="x", pady=(6, 0))
        ttk.Label(gallery, text="Tip: CUDA requires a compatible NVIDIA GPU and installed CUDA libraries. CPU mode works without them.", style="Muted.TLabel", wraplength=255).pack(anchor="w", pady=(9, 0))

        activity = ttk.Frame(outer, style="Card.TFrame", padding=12)
        activity.pack(fill="both", expand=False, pady=(12, 0))
        bar = ttk.Frame(activity, style="Card.TFrame")
        bar.pack(fill="x")
        ttk.Label(bar, text="Activity log", style="Section.TLabel").pack(side="left")
        ttk.Button(bar, text="Clear", command=self._clear_log).pack(side="right")
        self.log = tk.Text(activity, height=6, wrap="word", state="disabled", bg="#0D1520", fg="#C7D4E4", insertbackground=TEXT, relief="flat", font=("Consolas", 9), padx=9, pady=7)
        self.log.pack(fill="both", expand=True, pady=(8, 0))
        self._append("Ready. Select a video and choose a clip recipe.")
        shortcut_hint = ttk.Label(outer, text="Shortcuts: Ctrl+S save project  ·  Ctrl+Shift+N open project  ·  Ctrl+O import  ·  Ctrl+Shift+O output  ·  Ctrl+Enter create  ·  F5 refresh  ·  Ctrl+L clear log  ·  F1 help", style="Subtitle.TLabel")
        shortcut_hint.pack(anchor="w", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _install_shortcuts(self) -> None:
        """Install predictable desktop shortcuts without stealing text-edit keys."""
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="New project", command=self._new_project)
        file_menu.add_command(label="Open project…", accelerator="Ctrl+Shift+N", command=self._open_project)
        file_menu.add_command(label="Save project", accelerator="Ctrl+S", command=self._save_project)
        file_menu.add_command(label="Save project as…", command=self._save_project_as)
        file_menu.add_separator()
        file_menu.add_command(label="Import video…", accelerator="Ctrl+O", command=self._browse_video)
        file_menu.add_command(label="Choose export folder…", accelerator="Ctrl+Shift+O", command=self._browse_output)
        file_menu.add_separator()
        file_menu.add_command(label="Create clips", accelerator="Ctrl+Enter", command=self._start)
        file_menu.add_command(label="Open export folder", command=self._open_output)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)
        menu.add_cascade(label="File", menu=file_menu)
        edit_menu = tk.Menu(menu, tearoff=False)
        edit_menu.add_command(label="Clear activity log", accelerator="Ctrl+L", command=self._clear_log)
        menu.add_cascade(label="Edit", menu=edit_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="First-run setup guide", command=self._show_first_run_guide)
        help_menu.add_command(label="Keyboard shortcuts", accelerator="F1", command=self._show_shortcuts)
        menu.add_cascade(label="Help", menu=help_menu)
        self.configure(menu=menu)

        bindings = {
            "<Control-o>": self._browse_video,
            "<Control-s>": self._save_project,
            "<Control-Shift-N>": self._open_project,
            "<Control-Shift-O>": self._browse_output,
            "<Control-Return>": self._start,
            "<F5>": self._refresh_clip_list,
            "<Control-l>": self._clear_log,
            "<F1>": self._show_shortcuts,
        }
        for sequence, callback in bindings.items():
            self.bind_all(sequence, lambda _event, action=callback: self._dispatch_shortcut(action))

    def _dispatch_shortcut(self, action) -> str | None:
        # Modal onboarding/file dialogs own keyboard input while their grab is active.
        try:
            if self.grab_current() is not None:
                return None
        except tk.TclError:
            return None
        action()
        return "break"

    def _onboarding_state_path(self) -> Path:
        return Path.home() / ".clipforge" / "onboarding.json"

    def _show_guide_if_needed(self) -> None:
        state_path = self._onboarding_state_path()
        try:
            state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
        except (OSError, ValueError):
            state = {}
        if not state.get("completed", False):
            self._show_first_run_guide()

    def _show_first_run_guide(self) -> None:
        """Show an actionable first-run setup guide with live readiness checks."""
        existing = getattr(self, "_onboarding_window", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return

        dialog = tk.Toplevel(self)
        self._onboarding_window = dialog
        dialog.title("Welcome to ClipForge")
        dialog.configure(bg=BG)
        dialog.transient(self)
        dialog.resizable(False, False)
        screen_height = max(600, dialog.winfo_screenheight())
        dialog_height = min(580, screen_height - 80)
        dialog.geometry(f"650x{dialog_height}")
        dialog.minsize(560, min(500, dialog_height))
        dialog.grab_set()

        body = ttk.Frame(dialog, padding=16, style="Card.TFrame")
        body.pack(fill="both", expand=True, padx=10, pady=10)
        ttk.Label(body, text="Welcome to ClipForge", font=("Segoe UI", 21, "bold")).pack(anchor="w")
        ttk.Label(body, text="Let's get your editing workstation ready.", style="Muted.TLabel").pack(anchor="w", pady=(3, 10))

        # The walkthrough content scrolls independently; the action footer is
        # outside the canvas and therefore remains visible on short/high-DPI screens.
        scroll_shell = ttk.Frame(body, style="Card.TFrame")
        scroll_shell.pack(fill="both", expand=True)
        canvas = tk.Canvas(scroll_shell, bg=PANEL, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(scroll_shell, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        content = ttk.Frame(canvas, style="Card.TFrame")
        content_id = canvas.create_window((0, 0), window=content, anchor="nw")
        content.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(content_id, width=event.width))

        steps = (
            ("01  Import footage", "Choose an MP4, MOV, MKV, WebM or AVI file you own or have permission to edit."),
            ("02  Pick a starting recipe", "Balanced is a good first run. Fast uses the tiny speech model; Higher quality uses a larger model and takes longer."),
            ("03  Guide the discovery", "Describe a topic, person or moment to prioritize. Leave the prompt blank for general highlights."),
            ("04  Review before sharing", "Create clips, preview each export, check captions and framing, then publish only footage you have rights to use."),
        )
        for title, description in steps:
            block = ttk.Frame(content, style="Inner.TFrame", padding=10)
            block.pack(fill="x", pady=3)
            ttk.Label(block, text=title, font=("Segoe UI", 10, "bold"), style="Section.TLabel").pack(anchor="w")
            ttk.Label(block, text=description, wraplength=560, style="Muted.TLabel").pack(anchor="w", pady=(3, 0))

        readiness = ttk.Frame(content, style="Inner.TFrame", padding=11)
        readiness.pack(fill="x", pady=(11, 0))
        heading = ttk.Frame(readiness, style="Inner.TFrame")
        heading.pack(fill="x")
        ttk.Label(heading, text="Workstation readiness", style="Section.TLabel").pack(side="left")
        ttk.Button(heading, text="↻ Check again", command=self._run_readiness_check).pack(side="right")
        self._onboarding_status_var = tk.StringVar(value="Checking Python, FFmpeg, transcription and optional GPU support…")
        ttk.Label(readiness, textvariable=self._onboarding_status_var, style="Muted.TLabel", wraplength=555, justify="left").pack(anchor="w", pady=(8, 4))
        ttk.Label(readiness, text="Required: Python 3.10+, FFmpeg and Faster-Whisper. NVIDIA acceleration is optional; CPU mode remains available.", style="Muted.TLabel", wraplength=555).pack(anchor="w")

        actions = ttk.Frame(content, style="Card.TFrame")
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Copy dependency install command", command=self._copy_install_command).pack(side="left")
        ttk.Button(actions, text="FFmpeg download guide", command=lambda: webbrowser.open("https://ffmpeg.org/download.html")).pack(side="left", padx=(7, 0))

        footer = ttk.Frame(body, style="Card.TFrame")
        footer.pack(fill="x", side="bottom", pady=(10, 0))
        dont_show = tk.BooleanVar(value=False)
        ttk.Checkbutton(footer, text="Don't show automatically again", variable=dont_show).pack(side="left")

        def close_guide() -> None:
            if dont_show.get():
                state_path = self._onboarding_state_path()
                try:
                    state_path.parent.mkdir(parents=True, exist_ok=True)
                    state_path.write_text(json.dumps({"completed": True, "version": 2}, indent=2) + "\n", encoding="utf-8")
                except OSError as exc:
                    self._append(f"Could not save onboarding preference: {exc}")
            self._onboarding_status_var = None
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()
            self._onboarding_window = None

        ttk.Button(footer, text="Choose a video", command=lambda: (close_guide(), self._browse_video()), style="Accent.TButton").pack(side="right", padx=(0, 8))
        ttk.Button(footer, text="Continue", command=close_guide).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close_guide)
        self._run_readiness_check()

    def _copy_install_command(self) -> None:
        command = f'"{sys.executable}" -m pip install -r "{ROOT / "requirements.txt"}"'
        try:
            self.clipboard_clear()
            self.clipboard_append(command)
            self.update_idletasks()
            self._append("Copied dependency installation command to clipboard.")
            if self._onboarding_status_var is not None:
                self._onboarding_status_var.set("Install command copied. Run it in a terminal from the ClipForge folder.")
        except tk.TclError as exc:
            self._append(f"Could not copy install command: {exc}")

    def _run_readiness_check(self) -> None:
        if self._onboarding_check_running:
            return
        self._onboarding_check_running = True
        output_path = self.output_var.get()
        if self._onboarding_status_var is not None:
            self._onboarding_status_var.set("Checking workstation… this runs in the background.")

        def inspect() -> None:
            try:
                results = collect_readiness(output_path)
                lines = []
                for item in results:
                    marker = {"ready": "✓", "warning": "!", "required": "✗"}[item.status]
                    lines.append(f"{marker}  {item.name}: {item.detail}")
                required_missing = sum(item.status == "required" for item in results)
                warning_count = sum(item.status == "warning" for item in results)
                summary = "\n".join(lines) + f"\n\n{required_missing} required issue(s) · {warning_count} optional warning(s)"
                self.events.put(("readiness", summary))
            except Exception as exc:
                self.events.put(("readiness", f"System check could not complete: {exc}"))
            finally:
                self.events.put(("readiness_done", ""))

        threading.Thread(target=inspect, name="ClipForge-Readiness", daemon=True).start()

    def _show_shortcuts(self) -> None:
        messagebox.showinfo(
            "ClipForge keyboard shortcuts",
            "Ctrl+O  Import video\nCtrl+S  Save project\nCtrl+Shift+N  Open project\n"
            "Ctrl+Shift+O  Choose export folder\n"
            "Ctrl+Enter  Create clips\nF5  Refresh clip library\n"
            "Ctrl+L  Clear activity log\nF1  Show this help",
        )

    @staticmethod
    def _field(parent: ttk.Frame, label: str, widget: tk.Widget, row: int, col: int) -> None:
        # Widgets are constructed with `parent` as their Tk master, so keep
        # them in that same geometry-managed container (rather than packing
        # them into a wrapper they do not belong to).
        ttk.Label(parent, text=label, style="Muted.TLabel").grid(
            row=row * 2, column=col, sticky="w", padx=(0, 14), pady=(5, 2)
        )
        widget.grid(row=row * 2 + 1, column=col, sticky="ew", padx=(0, 14), pady=(0, 5))

    def _project_snapshot(self) -> ClipForgeProject:
        source = self.input_var.get().strip()
        return ClipForgeProject(
            title=self.current_project_path.stem if self.current_project_path else "Untitled project",
            media_paths=[source] if source else [],
            export_settings={
                "output": self.output_var.get(), "model": self.model_var.get(),
                "device": self.device_var.get(), "preset": self.preset_var.get(),
                "resolution": self.resolution_var.get(), "aspect_ratio": self.ratio_var.get(),
                "clips": self.clips_var.get(), "minimum_seconds": self.min_var.get(),
                "maximum_seconds": self.max_var.get(), "step_seconds": self.step_var.get(),
                "prompt": self.prompt_var.get(), "burn_captions": self.captions_var.get(),
                "caption_format": self.caption_format_var.get(), "caption_preset": self.caption_preset_var.get(),
                "audio_normalize": self.audio_normalize_var.get(), "framing": self.framing_var.get(),
                "reuse_transcript": self.reuse_transcript_var.get(),
            },
        )

    def _new_project(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showwarning("Processing active", "Wait for processing to finish before starting a new project.")
            return
        if self.input_var.get().strip() or self.current_project_path:
            if not messagebox.askyesno("New project", "Start a new project? Save your current settings first if you need them later."):
                return
        self.current_project_path = None
        self.input_var.set("")
        self.output_var.set(str(ROOT / "output"))
        self.model_var.set("tiny")
        self.device_var.set("cpu")
        self.preset_var.set("Balanced")
        self.resolution_var.set("720p · Recommended")
        self.ratio_var.set("9:16 · Vertical")
        self.clips_var.set(5)
        self.min_var.set(20)
        self.max_var.set(45)
        self.step_var.set("")
        self.prompt_var.set("")
        self.captions_var.set(False)
        self.caption_format_var.set("ASS · animated")
        self.caption_preset_var.set("Bold Pop")
        self.audio_normalize_var.set(False)
        self.reuse_transcript_var.set(True)
        self.framing_var.set("Center crop")
        self.video_info_var.set("No video selected")
        self.status_var.set("New project")
        self.title(f"ClipForge v{__version__} | Untitled project")

    def _save_project(self) -> None:
        if self.current_project_path is None:
            self._save_project_as()
            return
        try:
            self._project_snapshot().save(self.current_project_path)
            self._append(f"Project saved: {self.current_project_path.name}")
            self.status_var.set("Project saved")
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror("Could not save project", str(exc))

    def _save_project_as(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Save ClipForge project", defaultextension=".clipforge",
            filetypes=[("ClipForge project", "*.clipforge"), ("JSON", "*.json")],
        )
        if not path:
            return
        target = Path(path)
        try:
            self._project_snapshot().save(target)
        except (OSError, ValueError, TypeError, tk.TclError) as exc:
            messagebox.showerror("Could not save project", str(exc))
            return
        self.current_project_path = target
        self.title(f"ClipForge v{__version__} | {target.stem}")
        self._append(f"Project saved: {target.name}")
        self.status_var.set("Project saved")

    def _open_project(self) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showwarning("Processing active", "Wait for processing to finish before opening a project.")
            return
        path = filedialog.askopenfilename(
            title="Open ClipForge project",
            filetypes=[("ClipForge project", "*.clipforge *.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            project = ClipForgeProject.load(path)
            raw = project.export_settings
            models = {"tiny", "base", "small", "medium", "large-v3", "distil-small.en"}
            devices = {"cpu", "cuda", "hybrid · GPU then CPU"}
            presets = {"Fast · older PC", "Balanced", "Higher quality"}
            resolutions = {"720p · Recommended", "1080p · High quality"}
            ratios = {"9:16 · Vertical", "16:9 · Landscape", "1:1 · Square", "4:5 · Portrait"}
            model = raw.get("model", "tiny")
            device = raw.get("device", "cpu")
            preset = raw.get("preset", "Balanced")
            resolution = raw.get("resolution", "720p · Recommended")
            ratio = raw.get("aspect_ratio", "9:16 · Vertical")
            raw_clips = raw.get("clips", 5)
            raw_minimum = raw.get("minimum_seconds", 20)
            raw_maximum = raw.get("maximum_seconds", 45)
            if any(isinstance(value, bool) for value in (raw_clips, raw_minimum, raw_maximum)):
                raise ValueError("Project clip count and duration values must be numeric, not booleans.")
            clips = int(raw_clips)
            minimum = int(raw_minimum)
            maximum = int(raw_maximum)
            if any(float(value) != int(value) for value in (raw_clips, raw_minimum, raw_maximum)):
                raise ValueError("Project clip count and duration values must be whole numbers.")
            step_raw = raw.get("step_seconds", "")
            if isinstance(step_raw, bool):
                raise ValueError("Project scan step must be numeric.")
            step = "" if step_raw in (None, "") else str(float(step_raw))
            prompt = raw.get("prompt", "")
            captions = raw.get("burn_captions", False)
            output = raw.get("output", str(ROOT / "output"))
            if model not in models or device not in devices or preset not in presets:
                raise ValueError("Project contains an unsupported model, device, or preset.")
            if resolution not in resolutions or ratio not in ratios:
                raise ValueError("Project contains an unsupported resolution or aspect ratio.")
            if not 1 <= clips <= 100 or minimum < 1 or maximum < minimum:
                raise ValueError("Project contains invalid clip count or duration settings.")
            if step and (not math.isfinite(float(step)) or float(step) <= 0):
                raise ValueError("Project scan step must be a positive finite number.")
            if not isinstance(prompt, str) or not isinstance(captions, bool) or not isinstance(output, str):
                raise ValueError("Project prompt, caption toggle, or output path has an invalid type.")
            # All values are validated before any Tk variables are changed.
            new_input = project.media_paths[0] if project.media_paths else ""
            self.input_var.set(new_input)
            self.output_var.set(output)
            self.model_var.set(model)
            self.device_var.set(device)
            self.preset_var.set(preset)
            self.resolution_var.set(resolution)
            self.ratio_var.set(ratio)
            self.clips_var.set(clips)
            self.min_var.set(minimum)
            self.max_var.set(maximum)
            self.step_var.set(step)
            self.prompt_var.set(prompt)
            self.captions_var.set(captions)
            self.caption_format_var.set(caption_format)
            self.caption_preset_var.set(caption_preset)
            self.audio_normalize_var.set(audio_normalize)
            self.reuse_transcript_var.set(reuse_transcript)
            self.framing_var.set(framing)
            self.current_project_path = Path(path)
            self.title(f"ClipForge v{__version__} | {project.title}")
            source = Path(new_input).expanduser() if new_input else None
            if source and source.is_file():
                self._inspect_source_async(source)
            else:
                self._metadata_request_id += 1
                self.video_info_var.set("No video selected" if source is None else "Source file not found")
            self._append(f"Project opened: {Path(path).name}")
            self.status_var.set("Project loaded")
            self._refresh_clip_list()
        except (OSError, ValueError, TypeError, KeyError, tk.TclError) as exc:
            messagebox.showerror("Could not open project", str(exc))

    def _apply_preset(self, _event: object = None) -> None:
        preset = self.preset_var.get()
        if preset.startswith("Fast"):
            self.model_var.set("tiny"); self.clips_var.set(4); self.min_var.set(20); self.max_var.set(40); self.captions_var.set(False); self.resolution_var.set("720p · Recommended")
        elif preset == "Balanced":
            self.model_var.set("tiny"); self.clips_var.set(5); self.min_var.set(20); self.max_var.set(45); self.captions_var.set(False); self.resolution_var.set("720p · Recommended")
        else:
            self.model_var.set("base"); self.clips_var.set(8); self.min_var.set(25); self.max_var.set(60); self.captions_var.set(True); self.resolution_var.set("1080p · High quality")
        self._append(f"Applied preset: {preset}")

    def _open_editor(self) -> None:
        from clipforge.editor import EditorWindow
        initial = self.input_var.get().strip() or None
        EditorWindow(self, initial_media=initial)

    def _browse_video(self) -> None:
        path = filedialog.askopenfilename(title="Choose a video", filetypes=[("Video files", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v"), ("All files", "*.*")])
        if not path:
            return
        file = Path(path)
        self.input_var.set(path)
        self._append(f"Selected source: {file.name}")
        self._inspect_source_async(file)

    def _inspect_source_async(self, file: Path) -> None:
        """Probe media off the UI thread and discard stale results."""
        self._metadata_request_id += 1
        request_id = self._metadata_request_id
        self.video_info_var.set(f"{file.name}  ·  reading metadata…")

        def inspect() -> None:
            try:
                info = probe_video(file)
                value = f"{file.name}  ·  {info.display}"
            except (OSError, subprocess.TimeoutExpired) as exc:
                value = f"{file.name}  ·  metadata unavailable"
                self.events.put(("log", f"Could not inspect video metadata: {exc}"))
            self.events.put(("metadata", f"{request_id}\t{value}"))

        threading.Thread(target=inspect, name="ClipForge-Metadata", daemon=True).start()

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(title="Choose output folder")
        if path:
            self.output_var.set(path)
            self._refresh_clip_list()

    def _append(self, text: str) -> None:
        """Append diagnostics while bounding the Text widget's memory footprint."""
        self.log.configure(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        line_count = int(self.log.index("end-1c").split(".")[0])
        if line_count > 2000:
            self.log.delete("1.0", f"{line_count - 2000}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _start(self) -> None:
        video_text, output_text = self.input_var.get().strip(), self.output_var.get().strip()
        if not video_text:
            messagebox.showerror("Choose a video", "Select a video file first."); return
        if not output_text:
            messagebox.showerror("Choose an output folder", "Select a folder for your exported clips."); return
        video, output = Path(video_text).expanduser(), Path(output_text).expanduser()
        try:
            clips, minimum, maximum = self.clips_var.get(), self.min_var.get(), self.max_var.get()
            step_text = self.step_var.get().strip()
            step = float(step_text) if step_text else None
        except (ValueError, tk.TclError):
            messagebox.showerror("Check settings", "Enter valid whole numbers for clip settings and a positive scan step, if used."); return
        if not video.is_file():
            messagebox.showerror("Choose a video", "The selected video file could not be found."); return
        if not (1 <= clips <= 100) or minimum < 1 or maximum < minimum or (step is not None and (not math.isfinite(step) or step <= 0)):
            messagebox.showerror("Check settings", "Use 1–100 clips, valid durations (maximum ≥ minimum), and a positive scan step."); return
        if output.exists() and not output.is_dir():
            messagebox.showerror("Invalid output folder", "The selected output path is a file. Choose a folder instead."); return
        try:
            output.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Cannot use output folder", f"ClipForge cannot create that folder:\n{exc}"); return
        if self.worker and self.worker.is_alive():
            return
        if not shutil.which("ffmpeg"):
            messagebox.showerror("FFmpeg not found", "ClipForge needs FFmpeg. Install it, add its bin folder to PATH, then restart ClipForge.")
            return
        long_edge = 720 if self.resolution_var.get().startswith("720p") else 1080
        ratio = self.ratio_var.get().split(" · ")[0]
        dimensions = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5)}
        rw, rh = dimensions[ratio]
        if rw <= rh:
            width, height = long_edge * rw // rh, long_edge
        else:
            width, height = long_edge, long_edge * rh // rw
        width += width % 2
        height += height % 2
        device = self.device_var.get().split(" · ")[0]
        compute_type = "float16" if device == "cuda" else "int8"
        args = [sys.executable, "-u", "-m", "clipforge.engine", str(video), "--model", self.model_var.get(), "--device", device, "--compute-type", compute_type, "--aspect-ratio", ratio, "--clips", str(clips), "--min-seconds", str(minimum), "--max-seconds", str(maximum), "--width", str(width), "--height", str(height), "--output", str(output)]
        if step is not None:
            args.extend(["--step-seconds", str(step)])
        prompt = self.prompt_var.get().strip()
        if prompt:
            args.extend(["--prompt", prompt])
        if self.captions_var.get():
            args.append("--burn-captions")
        if self.caption_format_var.get().startswith("ASS"):
            args.extend(["--caption-format", "ass", "--caption-preset", self.caption_preset_var.get()])
        if self.audio_normalize_var.get():
            args.append("--audio-normalize")
        if self.reuse_transcript_var.get():
            args.append("--reuse-cached-transcript")
        if self.framing_var.get() == "Blur fill":
            args.extend(["--framing", "blur-fill"])
        elif self.framing_var.get() == "Smart face":
            args.extend(["--framing", "smart-face"])
        self.cancel_requested = False
        self.start_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.progress.stop()
        self.progress.configure(mode="determinate", maximum=100, value=0)
        self._progress_started_at = time.monotonic()
        self._progress_last_fraction = 0.0
        self.status_var.set("Starting transcription…")
        self._append(f"Starting: {video.name} · {width}×{height} · {ratio} export")
        self.worker = threading.Thread(target=self._run_process, args=(args,), daemon=True)
        self.worker.start()

    def _run_process(self, args: list[str]) -> None:
        try:
            proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, **process_group_options())
            with self._process_lock:
                self.process = proc
            if self.cancel_requested or self._closing:
                self._terminate_process_async(proc)
            assert proc.stdout is not None
            for line in proc.stdout:
                self.events.put(("log", line.rstrip()))
            code = proc.wait()
            with self._process_lock:
                self.process = None
            self.events.put(("done", str(code)))
        except Exception as exc:
            with self._process_lock:
                self.process = None
            self.events.put(("error", str(exc)))

    def _poll_events(self) -> None:
        try:
            # Bound work per tick so a noisy FFmpeg/Whisper log cannot freeze the UI.
            for _ in range(100):
                try:
                    kind, value = self.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "log":
                    if value.startswith("CLIPFORGE_PROGRESS|"):
                        try:
                            _tag, stage, raw_fraction = value.split("|", 2)
                            fraction = min(1.0, max(0.0, float(raw_fraction)))
                            # The bar is stage-local; elapsed time gives a rough
                            # remaining-time estimate without pretending to know total work.
                            self._progress_last_fraction = fraction
                            self.progress.configure(value=fraction * 100)
                            elapsed = max(0.0, time.monotonic() - self._progress_started_at)
                            eta = elapsed * (1.0 - fraction) / fraction if fraction > 0.02 else 0.0
                            eta_text = f" · ~{int(eta)}s left" if eta > 1 else ""
                            self.status_var.set(f"{stage.title()} · {fraction:.0%}{eta_text}")
                        except (ValueError, tk.TclError):
                            pass
                    else:
                        self._append(value)
                elif kind == "metadata":
                    request_text, display = value.split("\t", 1)
                    if int(request_text) == self._metadata_request_id:
                        self.video_info_var.set(display)
                elif kind == "readiness":
                    if self._onboarding_status_var is not None:
                        try:
                            self._onboarding_status_var.set(value)
                        except tk.TclError:
                            self._onboarding_status_var = None
                elif kind == "readiness_done":
                    self._onboarding_check_running = False
                elif kind == "edit_done":
                    self._single_export_active = False
                    self.status_var.set("Edited clip rendered")
                    self._refresh_clip_list()
                elif kind == "edit_failed":
                    self._single_export_active = False
                    self.status_var.set("Single-clip export failed")
                    messagebox.showerror("Re-export failed", value)
                else:
                    self.progress.stop()
                    self.start_button.configure(state="normal")
                    self.cancel_button.configure(state="disabled")
                    if kind == "done" and self.cancel_requested:
                        self.status_var.set("Cancelled · no further clips will be processed")
                        self._append("Processing cancelled by user.")
                    elif kind == "done" and value == "0":
                        self.status_var.set("Complete · your clips are ready")
                        self._append("Finished successfully.")
                        self._refresh_clip_list()
                        messagebox.showinfo("Clips ready", f"Your clips are saved in:\n{self.output_var.get()}")
                    elif kind == "done":
                        self.status_var.set(f"Stopped · process exit code {value}")
                        self._append(f"Process exited with code {value}.")
                        messagebox.showerror("ClipForge couldn't finish", "Check the Activity log for details, then retry after fixing the reported issue.")
                    else:
                        self.status_var.set("Error · see Activity log")
                        self._append("Error: " + value)
                        messagebox.showerror("ClipForge error", value)
        except queue.Empty:
            pass
        self._schedule_after(80, self._poll_events)

    def _terminate_process_async(self, proc: subprocess.Popen[str]) -> None:
        def terminate() -> None:
            try:
                terminate_process_tree(proc)
            except (OSError, subprocess.SubprocessError) as exc:
                self.events.put(("log", f"Could not stop process tree: {exc}"))
        threading.Thread(target=terminate, name="ClipForge-Terminate", daemon=True).start()

    def _cancel(self) -> None:
        """Request cancellation without blocking the Tk event loop."""
        if not (self.worker and self.worker.is_alive()):
            self._append("No active processing process to cancel.")
            return
        self.cancel_requested = True
        self.status_var.set("Cancelling…")
        self._append("Cancellation requested. Stopping the engine and any active encoder.")
        with self._process_lock:
            proc = self.process
        if proc is not None and proc.poll() is None:
            self._terminate_process_async(proc)

    def _on_close(self) -> None:
        worker_active = bool(self.worker and self.worker.is_alive())
        if worker_active:
            if not messagebox.askyesno("Processing is active", "Stop processing and close ClipForge?"):
                return
            self._closing = True
            self.cancel_requested = True
            with self._process_lock:
                proc = self.process
            if proc is not None and proc.poll() is None:
                self._terminate_process_async(proc)
            self._schedule_after(100, self._wait_for_worker_close)
            return
        self.destroy()

    def _wait_for_worker_close(self) -> None:
        if self.worker and self.worker.is_alive():
            self._schedule_after(100, self._wait_for_worker_close)
        else:
            self.destroy()

    def _refresh_clip_list(self) -> None:
        output = Path(self.output_var.get()).expanduser()
        self.clip_list.delete(0, "end")
        self._clip_entries = []
        clips = sorted(output.glob("clip_*.mp4"), key=lambda p: p.name.lower()) if output.is_dir() else []
        report_path = output / "clip_report.csv"
        report: dict[str, dict[str, str]] = {}
        if report_path.is_file():
            try:
                with report_path.open("r", encoding="utf-8-sig", newline="") as handle:
                    report = {row.get("clip", ""): row for row in csv.DictReader(handle)}
            except (OSError, csv.Error):
                self._append("Could not read clip_report.csv; showing filenames only.")
        for clip in clips:
            row = report.get(clip.name, {})
            duration = row.get("duration_seconds", "")
            score = row.get("score", "")
            reasons = row.get("score_reasons", "")
            excerpt = row.get("transcript_excerpt", "")
            label = clip.stem
            if duration:
                label += f" · {duration}s"
            if score:
                label += f" · score {score}"
            self.clip_list.insert("end", label)
            self._clip_entries.append({"clip": clip.name, "reasons": reasons, "excerpt": excerpt, **row})
        if clips:
            self.clip_list.selection_set(0)
            self._show_selected_clip_details(0)
        else:
            self.clip_detail_var.set("No exported clips found yet.")
        self._append(f"Clip library refreshed: {len(clips)} video(s) found.")

    def _show_selected_clip_details(self, index: int) -> None:
        if 0 <= index < len(self._clip_entries):
            item = self._clip_entries[index]
            reasons = item.get("reasons") or "No scoring explanation available."
            excerpt = item.get("excerpt") or "No transcript excerpt available."
            self.clip_detail_var.set(f"Why: {reasons}\n\n{excerpt[:220]}")

    def _open_selected_srt(self) -> None:
        selection = self.clip_list.curselection()
        if not selection:
            messagebox.showinfo("Select a clip", "Choose an exported clip first.")
            return
        index = selection[0]
        name = self._clip_entries[index]["clip"] if index < len(self._clip_entries) else self.clip_list.get(index).split(" · ")[0] + ".mp4"
        subtitle = Path(self.output_var.get()).expanduser() / (Path(name).stem + ".srt")
        if not subtitle.is_file():
            messagebox.showinfo("SRT unavailable", "No SRT sidecar was found for this clip.")
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(subtitle))
            else:
                webbrowser.open(subtitle.resolve().as_uri())
        except (OSError, AttributeError) as exc:
            messagebox.showerror("Could not open SRT", str(exc))

    def _edit_selected_caption(self) -> None:
        selection = self.clip_list.curselection()
        if not selection:
            messagebox.showinfo("Select a clip", "Choose a clip first.")
            return
        index = selection[0]
        item = self._clip_entries[index]
        required = ("source", "start_seconds", "end_seconds", "width", "height")
        if not all(item.get(key) for key in required):
            messagebox.showwarning("Re-export metadata unavailable",
                                   "This clip was created before alpha3 report metadata. Re-create it with alpha3 to enable one-clip re-export.")
            return
        sidecar = Path(self.output_var.get()).expanduser() / (Path(item["clip"]).stem + ".srt")
        if sidecar.is_file():
            try:
                raw = sidecar.read_text(encoding="utf-8-sig")
                lines = [line.strip() for line in raw.splitlines()
                         if line.strip() and "-->" not in line and not line.strip().isdigit()]
                initial = "\n".join(lines)
            except OSError as exc:
                messagebox.showerror("Caption read failed", str(exc), parent=self); return
        else:
            initial = item.get("excerpt", "")
        dialog = tk.Toplevel(self)
        dialog.title("Edit clip caption")
        dialog.geometry("560x300")
        dialog.transient(self); dialog.grab_set()
        ttk.Label(dialog, text="Edit caption text. Save will re-render only this clip, without running Whisper.").pack(anchor="w", padx=12, pady=(12, 6))
        editor = tk.Text(dialog, wrap="word", height=10)
        editor.pack(fill="both", expand=True, padx=12, pady=6)
        editor.insert("1.0", initial)
        buttons = ttk.Frame(dialog); buttons.pack(fill="x", padx=12, pady=(0, 12))
        def save() -> None:
            if self._single_export_active:
                messagebox.showinfo("Export in progress", "Wait for the current single-clip export to finish.", parent=dialog)
                return
            text = editor.get("1.0", "end-1c").strip()
            if not text:
                messagebox.showwarning("Caption is empty", "Enter caption text before re-rendering.", parent=dialog); return
            from .reexport import reexport_single_clip
            from .engine import Candidate
            try:
                start, end = float(item["start_seconds"]), float(item["end_seconds"])
                width, height = int(item["width"]), int(item["height"])
                framing = item.get("framing", "center-crop")
            except (ValueError, TypeError) as exc:
                messagebox.showerror("Invalid clip metadata", str(exc), parent=dialog); return
            output_path = Path(self.output_var.get()).expanduser() / item["clip"]
            self._single_export_active = True
            dialog.destroy()
            self.status_var.set("Re-rendering edited clip…")
            def work() -> None:
                try:
                    reexport_single_clip(item["source"], start, end,
                                         output_path, text,
                                         width=width, height=height, framing=framing,
                                         caption_format="srt", burn_captions=True)
                    self.events.put(("log", f"Re-rendered {item['clip']} with edited captions. Whisper was not run."))
                    self.events.put(("edit_done", item["clip"]))
                except Exception as exc:
                    self.events.put(("edit_failed", str(exc)))
            threading.Thread(target=work, name="ClipForge-SingleClipExport", daemon=True).start()
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Save & re-render", command=save).pack(side="right", padx=6)

    def _open_selected_clip(self) -> None:
        selection = self.clip_list.curselection()
        if not selection:
            messagebox.showinfo("Select a clip", "Choose an exported clip from the list first.")
            return
        index = selection[0]
        filename = self._clip_entries[index]["clip"] if index < len(self._clip_entries) else self.clip_list.get(index).split(" · ")[0] + ".mp4"
        clip = Path(self.output_var.get()).expanduser() / filename
        if not clip.is_file():
            messagebox.showerror("Clip not found", "This clip may have been moved or deleted. Refresh the export folder and try again.")
            self._refresh_clip_list()
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(clip))
            else:
                webbrowser.open(clip.resolve().as_uri())
        except (OSError, AttributeError) as exc:
            messagebox.showerror("Could not preview clip", str(exc))

    def _check_ffmpeg(self) -> None:
        if shutil.which("ffmpeg"):
            self._append("FFmpeg detected. Export tools are ready.")
        else:
            self._append("FFmpeg was not detected on PATH. Install FFmpeg before creating clips.")

    def _open_output(self) -> None:
        path = Path(self.output_var.get()).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                subprocess.Popen(["explorer", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror("Cannot open output folder", str(exc))


if __name__ == "__main__":
    ClipForgeApp().mainloop()
