import tempfile
import unittest
from pathlib import Path
from clipforge.autosave import AutoSaveManager
from clipforge.project import ClipForgeProject
from clipforge.timeline import Timeline, TimelineTrack, TimelineClip

class AutoSaveTests(unittest.TestCase):
    def project(self):
        timeline = Timeline()
        track = TimelineTrack('v1', 'video', 'VIDEO 1')
        track.add(TimelineClip('c1', '/tmp/source.mp4', 0, 4, 0, 'v1', 'video', 'Opening'))
        timeline.add_track(track)
        return ClipForgeProject(title='Recovery test', timeline=timeline, media_paths=['/tmp/source.mp4'])

    def test_atomic_autosave_can_be_recovered(self):
        with tempfile.TemporaryDirectory() as folder:
            manager = AutoSaveManager(Path(folder) / 'recovery.clipforge')
            manager.save(self.project())
            self.assertTrue(manager.exists())
            loaded = manager.load()
            self.assertEqual(loaded.title, 'Recovery test')
            self.assertEqual(loaded.timeline.tracks[0].clips[0].label, 'Opening')
            self.assertIsNotNone(manager.saved_at())

    def test_clear_removes_snapshot_and_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            manager = AutoSaveManager(Path(folder) / 'recovery.clipforge')
            manager.save(self.project())
            manager.clear()
            self.assertFalse(manager.exists())
            self.assertIsNone(manager.saved_at())

    def test_corrupt_metadata_does_not_break_recovery_detection(self):
        with tempfile.TemporaryDirectory() as folder:
            manager = AutoSaveManager(Path(folder) / 'recovery.clipforge')
            manager.save(self.project())
            manager.meta_path.write_text('{broken', encoding='utf-8')
            self.assertTrue(manager.exists())
            self.assertIsNone(manager.saved_at())

if __name__ == '__main__': unittest.main()
