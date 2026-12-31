import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clipforge.auto_clip import build_auto_timeline, score_audio_peaks, trim_word_ranges
from clipforge.captions import ellipsize_caption
from clipforge.engine import SpeechSegment, WordTiming, Candidate
from clipforge.timeline import Timeline

class AutoClipTests(unittest.TestCase):
    def test_populates_synced_video_audio_and_caption_tracks(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'sample.mp4'; source.write_bytes(b'fake')
            words=[WordTiming(i*1.0,i*1.0+.6,w) for i,w in enumerate(('This','is','a','really','important','story','about','how','we','learn','the','truth','today','and','why','it','matters','to','everyone'))]
            segment=SpeechSegment(0,19,'This is a really important story about how we learn the truth today and why it matters to everyone.',words)
            timeline,chosen=build_auto_timeline(source,[segment],count=1,min_len=10,max_len=30,
                rms_windows=[(0,5,.8),(5,10,.4)],scene_changes=[])
            tracks={t.kind:t for t in timeline.tracks}
            self.assertTrue(tracks['video'].clips); self.assertTrue(tracks['audio'].clips); self.assertTrue(tracks['text'].clips)
            v=tracks['video'].clips[0]; a=tracks['audio'].clips[0]; cap=tracks['text'].clips[0]
            self.assertEqual((v.timeline_start,v.duration),(a.timeline_start,a.duration))
            self.assertEqual(v.timeline_start,cap.timeline_start)
            self.assertTrue(Path(cap.source).is_file())

    def test_audio_energy_boosts_dynamic_candidate(self):
        quiet=Candidate(0,5,2,'quiet',features={}); loud=Candidate(5,10,2,'loud',features={})
        score_audio_peaks([quiet,loud],[(0,5,.1),(5,10,.9)])
        self.assertGreater(loud.score,quiet.score)

    def test_cleanup_uses_word_boundaries_and_removes_fillers(self):
        words=[WordTiming(0,.3,'Hello'),WordTiming(.35,.5,'um'),WordTiming(.6,.9,'there'),
               WordTiming(2,2.3,'friend')]
        ranges=trim_word_ranges(SpeechSegment(0,2.5,'Hello um there friend',words),silence_gap=.8)
        self.assertEqual(ranges,[(0,.3),(.6,.9),(2,2.3)])
        for start,end in ranges:
            self.assertIn(start,[w.start for w in words]); self.assertIn(end,[w.end for w in words])

if __name__=='__main__': unittest.main()

class AutoClipRenderTests(unittest.TestCase):
    def test_generated_caption_track_burns_in_end_to_end(self):
        import shutil, subprocess
        from clipforge.timeline_render import render_timeline
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'): self.skipTest('FFmpeg tools unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=navy:s=320x240:r=24:d=6',
                '-f','lavfi','-i','sine=frequency=440:duration=6','-shortest','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(source)],check=True)
            words=[WordTiming(i*.3,i*.3+.22,w) for i,w in enumerate('This is a really important story about how we learned something useful today'.split())]
            seg=SpeechSegment(0,5,'This is a really important story about how we learned something useful today',words)
            timeline,_=build_auto_timeline(source,[seg],count=1,min_len=3,max_len=6,rms_windows=[],scene_changes=[])
            output=Path(tmp)/'auto-captioned.mp4'
            render_timeline(timeline,output,width=320,height=240,burn_captions=True)
            self.assertTrue(output.is_file()); self.assertGreater(output.stat().st_size,1000)

class CaptionPillLayoutTests(unittest.TestCase):
    def test_ellipsized_caption_never_exceeds_pill_content_width(self):
        measure=lambda value: len(value)*7
        label=ellipsize_caption('A clean opening hook',70,measure)
        self.assertLessEqual(measure(label),70)
        self.assertTrue(label.endswith('…'))
        self.assertEqual(ellipsize_caption('OK',30,measure),'OK')
