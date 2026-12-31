import os
import time
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - platform dependent
    tk = None


def _display_available():
    if tk is None or not os.environ.get("DISPLAY"):
        return False
    try:
        root = tk.Tk()
        root.withdraw()
        root.destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(_display_available(), "Tk GUI smoke test requires a working display (use Xvfb on Linux)")
class GuiSmokeTests(unittest.TestCase):
    def test_app_starts_and_onboarding_can_be_reopened(self):
        from app import ClipForgeApp

        app = ClipForgeApp()
        try:
            app.update_idletasks()
            app.update()
            self.assertIn("ClipForge v0.5.2", app.title())
            app._show_first_run_guide()
            first = app._onboarding_window
            self.assertIsNotNone(first)
            app._show_first_run_guide()
            self.assertIs(first, app._onboarding_window)
            app.update_idletasks()
            app.update()
            self.assertIsNotNone(app._onboarding_status_var)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and "ffmpeg:" not in app._onboarding_status_var.get().lower():
                time.sleep(0.05)
                app.update()
            self.assertIn("ffmpeg:", app._onboarding_status_var.get().lower())
            app._copy_install_command()
            self.assertIn("pip install -r", app.clipboard_get())
        finally:
            app.destroy()

    def test_onboarding_footer_remains_visible_in_adaptive_dialog(self):
        from app import ClipForgeApp
        app = ClipForgeApp()
        try:
            app._show_first_run_guide()
            dialog = app._onboarding_window
            app.update_idletasks()
            height = int(dialog.geometry().split("+")[0].split("x")[1])
            self.assertLessEqual(height, 580)
            buttons = [child for child in dialog.winfo_children()]
            self.assertTrue(buttons)
            self.assertTrue(dialog.grab_current())
        finally:
            app.destroy()

    def test_clip_gallery_uses_report_details(self):
        from app import ClipForgeApp
        app = ClipForgeApp()
        try:
            with tempfile.TemporaryDirectory() as folder:
                output = Path(folder)
                (output / "clip_01.mp4").touch()
                (output / "clip_01.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
                (output / "clip_report.csv").write_text(
                    "clip,duration_seconds,score,score_reasons,transcript_excerpt\n"
                    'clip_01.mp4,12.5,8.2,"hook language, question","A useful excerpt"\n',
                    encoding="utf-8")
                app.output_var.set(folder)
                app._refresh_clip_list()
                self.assertIn("12.5s", app.clip_list.get(0))
                self.assertIn("score 8.2", app.clip_list.get(0))
                self.assertIn("hook language", app.clip_detail_var.get())
                self.assertIn("A useful excerpt", app.clip_detail_var.get())
        finally:
            app.destroy()

    def test_editor_trim_project_roundtrip_and_playhead_preview(self):
        import subprocess
        import tkinter as tk
        from clipforge.editor import EditorWindow
        from clipforge.project import ClipForgeProject
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "source.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=size=320x240:rate=10", "-t", "2", "-pix_fmt", "yuv420p", str(video)], check=True)
            root = tk.Tk(); root.withdraw()
            editor = EditorWindow(root)
            try:
                editor.add_media(video)
                editor.media_list.selection_set(0)
                editor._add_selected()
                self.assertEqual(len(editor.video_track.clips), 1)
                self.assertEqual(len(editor.audio_track.clips), 1)
                clip = editor.video_track.clips[0]
                trimmed = clip.__class__(clip.id, clip.source, .2, clip.source_out, .2,
                                         clip.track_id, clip.kind, clip.label)
                editor.history.perform(editor.video_track.replace, trimmed)
                self.assertAlmostEqual(editor.video_track.clips[0].source_in, .2)
                self.assertTrue(editor.history.undo())
                editor._sync_track_refs()
                project_path = Path(folder) / "test.clipforge"
                ClipForgeProject(timeline=editor.timeline, media_paths=[str(video)]).save(project_path)
                loaded = ClipForgeProject.load(project_path)
                self.assertEqual(len(loaded.timeline.tracks), 3)
                self.assertEqual(len(loaded.timeline.tracks[2].clips), 1)
                editor.playhead = .5
                editor._render_preview()
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    root.update(); editor.update()
                    if editor._preview_image is not None: break
                    time.sleep(.05)
                self.assertIsNotNone(editor._preview_image)
            finally:
                editor.destroy(); root.destroy()


    def test_editor_continuous_playback_starts_and_stops_cleanly(self):
        import subprocess
        import tkinter as tk
        from clipforge.editor import EditorWindow
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "playback.mp4"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=size=320x240:rate=12", "-t", "2", "-pix_fmt", "yuv420p", str(video)], check=True)
            root = tk.Tk(); root.withdraw()
            editor = EditorWindow(root)
            try:
                editor.add_media(video)
                editor.media_list.selection_set(0); editor._add_selected()
                editor._toggle_play()
                self.assertTrue(editor._playing)
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and editor._preview_image is None:
                    root.update(); editor.update(); time.sleep(.03)
                self.assertIsNotNone(editor._preview_image)
                self.assertIsNotNone(editor._frame_reader)
                from types import SimpleNamespace
                editor._timeline_click(SimpleNamespace(x=130, y=205))
                editor._timeline_release(SimpleNamespace(x=130, y=205))
                self.assertTrue(editor._playing)  # scrubbing while playing resumes from the new position
                self.assertAlmostEqual(editor.playhead, 1.0, delta=.1)
                editor._toggle_play()
                self.assertFalse(editor._playing)
                self.assertIsNone(editor._frame_reader)
                self.assertIsNone(editor._audio_process)
            finally:
                editor.destroy(); root.destroy()

    def test_editor_imports_audio_only_media_to_audio_track(self):
        import subprocess
        import tkinter as tk
        from clipforge.editor import EditorWindow
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "podcast.wav"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=1", str(audio)], check=True)
            root = tk.Tk(); root.withdraw()
            editor = EditorWindow(root)
            try:
                editor.add_media(audio)
                editor.media_list.selection_set(0); editor._add_selected()
                self.assertEqual(len(editor.video_track.clips), 0)
                self.assertEqual(len(editor.audio_track.clips), 1)
                self.assertEqual(editor.audio_track.clips[0].source, str(audio.resolve()))
            finally:
                editor.destroy(); root.destroy()

    def test_project_title_uses_current_release_version(self):
        from app import ClipForgeApp

        app = ClipForgeApp()
        try:
            app._new_project()
            self.assertIn("ClipForge v0.5.2", app.title())
        finally:
            app.destroy()

    def test_new_project_resets_all_recipe_and_export_settings(self):
        from app import ClipForgeApp, ROOT
        app = ClipForgeApp()
        try:
            app.input_var.set("old.mp4")
            app.output_var.set("old-output")
            app.model_var.set("large-v3")
            app.device_var.set("cuda")
            app.preset_var.set("Higher quality")
            app.resolution_var.set("1080p · High quality")
            app.ratio_var.set("1:1 · Square")
            app.clips_var.set(9); app.min_var.set(30); app.max_var.set(80)
            app.step_var.set("5"); app.prompt_var.set("old prompt"); app.captions_var.set(True)
            with patch("app.messagebox.askyesno", return_value=True):
                app._new_project()
            self.assertEqual(app.input_var.get(), "")
            self.assertEqual(app.output_var.get(), str(ROOT / "output"))
            self.assertEqual(app.model_var.get(), "tiny")
            self.assertEqual(app.device_var.get(), "cpu")
            self.assertEqual(app.preset_var.get(), "Balanced")
            self.assertEqual(app.resolution_var.get(), "720p · Recommended")
            self.assertEqual(app.ratio_var.get(), "9:16 · Vertical")
            self.assertEqual((app.clips_var.get(), app.min_var.get(), app.max_var.get()), (5, 20, 45))
            self.assertEqual((app.step_var.get(), app.prompt_var.get(), app.captions_var.get()), ("", "", False))
        finally:
            app.destroy()

    def test_save_as_failure_does_not_change_project_identity(self):
        from app import ClipForgeApp
        app = ClipForgeApp()
        try:
            original = Path("existing.clipforge")
            app.current_project_path = original
            old_title = app.title()
            with patch("app.filedialog.asksaveasfilename", return_value="new.clipforge"), \
                 patch.object(app, "_project_snapshot") as snapshot, \
                 patch("app.messagebox.showerror"):
                snapshot.return_value.save.side_effect = OSError("disk full")
                app._save_project_as()
            self.assertEqual(app.current_project_path, original)
            self.assertEqual(app.title(), old_title)
        finally:
            app.destroy()

    def test_invalid_project_settings_do_not_partially_update_ui(self):
        from app import ClipForgeApp
        from clipforge.project import ClipForgeProject
        app = ClipForgeApp()
        try:
            app.input_var.set("keep.mp4")
            app.current_project_path = Path("keep.clipforge")
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "invalid.clipforge"
                ClipForgeProject(export_settings={"clips": "five"}).save(path)
                with patch("app.filedialog.askopenfilename", return_value=str(path)), \
                     patch("app.messagebox.showerror"):
                    app._open_project()
            self.assertEqual(app.input_var.get(), "keep.mp4")
            self.assertEqual(app.current_project_path, Path("keep.clipforge"))
        finally:
            app.destroy()

    def test_global_shortcuts_are_suppressed_while_modal_grab_is_active(self):
        from app import ClipForgeApp
        app = ClipForgeApp()
        dialog = None
        called = []
        try:
            dialog = __import__("tkinter").Toplevel(app)
            dialog.grab_set()
            self.assertIsNone(app._dispatch_shortcut(lambda: called.append(True)))
            self.assertEqual(called, [])
        finally:
            if dialog is not None:
                try: dialog.grab_release(); dialog.destroy()
                except Exception: pass
            app.destroy()

    def test_cancel_dispatches_process_termination_off_ui_thread(self):
        from app import ClipForgeApp
        from types import SimpleNamespace
        import time
        app = ClipForgeApp()
        try:
            app.worker = SimpleNamespace(is_alive=lambda: True)
            app.process = SimpleNamespace(poll=lambda: None)
            finished = []
            def slow_terminate(_proc):
                time.sleep(0.25)
                finished.append(True)
            with patch("app.terminate_process_tree", side_effect=slow_terminate):
                started = time.monotonic()
                app._cancel()
                elapsed = time.monotonic() - started
            self.assertLess(elapsed, 0.15)
            deadline = time.monotonic() + 2
            while not finished and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(finished)
        finally:
            app.destroy()


    def test_editor_window_imports_adds_splits_and_undoes_timeline_clip(self):
        from clipforge.editor import EditorWindow
        from clipforge.media import VideoInfo
        root = tk.Tk(); root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / "sample.mp4"
                source.write_bytes(b"sample")
                with patch("clipforge.editor.probe_video", return_value=VideoInfo(20.0, 1280, 720, 6)):
                    editor = EditorWindow(root, initial_media=str(source))
                    editor.update_idletasks()
                    editor.media_list.selection_set(0)
                    editor._add_selected()
                    self.assertEqual(len(editor.video_track.clips), 1)
                    self.assertIn("00:20.00", editor.time_label.cget("text"))
                    editor.playhead = 8.0
                    editor._split()
                    self.assertEqual(len(editor.video_track.clips), 2)
                    editor._undo()
                    self.assertEqual(len(editor.video_track.clips), 1)
                    editor.destroy()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
