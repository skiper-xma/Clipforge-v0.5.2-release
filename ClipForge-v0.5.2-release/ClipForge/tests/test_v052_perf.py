import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from clipforge import __version__
from clipforge import optional_media


class Beta52PerformanceTests(unittest.TestCase):
    def test_extract_png_batch_falls_back_for_each_missing_timestamp(self):
        with patch.object(optional_media, 'av', None), patch.object(optional_media, 'extract_png', side_effect=lambda p, t, width: f'{t}'.encode()) as extract:
            result = optional_media.extract_png_batch('sample.mp4', [2, 1, 2], width=80)
        self.assertEqual(result, [(1.0, b'1.0'), (2.0, b'2.0')])
        self.assertEqual(extract.call_count, 2)

    def test_waveform_aborts_when_pcm_exceeds_16_mib(self):
        class FakeProc:
            def __init__(self, *a, **kw):
                self.stdout = io.BytesIO(b'x' * (16 * 1024 * 1024 + 1))
                self.stderr = io.BytesIO(b'')
                self.returncode = None
            def kill(self): self.returncode = -9
            def communicate(self, timeout=None): return b'', b''
            def poll(self): return self.returncode
            def wait(self, timeout=None): self.returncode = self.returncode or 0; return self.returncode
        with patch('subprocess.Popen', FakeProc), patch('clipforge.engine.require_ffmpeg', return_value='ffmpeg'):
            with self.assertRaisesRegex(RuntimeError, '16 MiB'):
                optional_media.waveform_peaks('large.mp4')

    def test_version_is_single_source_of_truth(self):
        root = Path(__file__).resolve().parents[1]
        app = (root / 'app.py').read_text(encoding='utf-8')
        editor = (root / 'clipforge' / 'editor.py').read_text(encoding='utf-8')
        self.assertEqual(__version__, '0.5.2')
        self.assertIn('ClipForge v{__version__}', app)
        self.assertIn('ClipForge v{__version__}', editor)
        self.assertNotIn('0.5.0-beta6', app + editor)


class SRTCacheTests(unittest.TestCase):
    def test_srt_cache_invalidates_on_mtime_change(self):
        try:
            import tkinter
            from clipforge.editor import EditorWindow
        except ImportError:
            self.skipTest('Tkinter unavailable')
        obj = object.__new__(EditorWindow)
        obj._srt_cache = {}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'captions.srt'
            path.write_text('1\n00:00:00,000 --> 00:00:01,000\nfirst\n', encoding='utf-8')
            first = obj._cached_srt(path)
            path.write_text('1\n00:00:00,000 --> 00:00:01,000\nsecond\n', encoding='utf-8')
            os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 2_000_000))
            second = obj._cached_srt(path)
        self.assertEqual(first[0].text, 'first')
        self.assertEqual(second[0].text, 'second')


if __name__ == '__main__':
    unittest.main()

class RoundedImageCacheGuiTests(unittest.TestCase):
    def test_rounded_image_reuses_bounded_photo_cache(self):
        try:
            import tkinter as tk
            from clipforge import ui_widgets
            if ui_widgets.Image is None:
                self.skipTest('Pillow unavailable')
        except ImportError:
            self.skipTest('Tkinter unavailable')
        ui_widgets._ROUNDED_CACHE.clear()
        try:
            root = tk.Tk(); root.withdraw()
        except tk.TclError:
            self.skipTest('No working Tk display')
        try:
            canvas = tk.Canvas(root, width=100, height=40)
            first = ui_widgets.rounded_image(canvas, 0, 0, 80, 24, fill='#123456')
            before = len(ui_widgets._ROUNDED_CACHE)
            second = ui_widgets.rounded_image(canvas, 5, 5, 85, 29, fill='#123456')
            self.assertEqual(len(ui_widgets._ROUNDED_CACHE), before)
            self.assertEqual(canvas.type(first), 'image')
            self.assertEqual(canvas.type(second), 'image')
            self.assertLessEqual(len(ui_widgets._ROUNDED_CACHE), ui_widgets._ROUNDED_CACHE_LIMIT)
        finally:
            root.destroy()
