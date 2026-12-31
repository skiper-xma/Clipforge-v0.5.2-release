import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from clipforge.timeline import Timeline, TimelineClip, TimelineTrack
from clipforge.timeline_render import render_timeline


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class TimelineRenderIntegrationTests(unittest.TestCase):
    def _source(self, path, color):
        subprocess.run(['ffmpeg','-y','-hide_banner','-loglevel','error','-f','lavfi','-i',
                        f'color=c={color}:s=320x240:r=25','-f','lavfi','-i',
                        'sine=frequency=440:sample_rate=48000','-t','2','-c:v','libx264',
                        '-pix_fmt','yuv420p','-c:a','aac',str(path)], check=True)

    def test_timeline_export_mixes_delayed_audio_and_crossfades_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, music, out = [Path(tmp)/name for name in ('a.mp4','b.mp4','music.mp4','out.mp4')]
            self._source(a, 'red'); self._source(b, 'blue'); self._source(music, 'green')
            tl = Timeline(frame_rate=25)
            vt = TimelineTrack('v','video','VIDEO')
            at = TimelineTrack('a','audio','AUDIO')
            tl.add_track(vt); tl.add_track(at)
            vt.add(TimelineClip('v1',str(a),0,2,0,'v','video','A'))
            vt.add(TimelineClip('v2',str(b),0,2,2,'v','video','B'))
            at.add(TimelineClip('a1',str(a),0,2,0,'a','audio','dialogue'))
            at.add(TimelineClip('a2',str(music),0,2,0.5,'a','audio','music'))
            render_timeline(tl,out,width=320,height=240,transition='crossfade',fade_duration=.25)
            self.assertTrue(out.is_file())
            probe=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(out)],capture_output=True,text=True,check=True)
            self.assertGreater(float(probe.stdout.strip()),3.4)

    def test_gapless_audio_uses_acrossfade_with_crossfade_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b,out=[Path(tmp)/name for name in ('a.mp4','b.mp4','out.mp4')]
            self._source(a,'red'); self._source(b,'blue')
            tl=Timeline(frame_rate=25); vt=TimelineTrack('v','video','VIDEO'); at=TimelineTrack('a','audio','AUDIO')
            tl.add_track(vt); tl.add_track(at)
            vt.add(TimelineClip('v1',str(a),0,2,0,'v','video','A')); vt.add(TimelineClip('v2',str(b),0,2,2,'v','video','B'))
            at.add(TimelineClip('a1',str(a),0,2,0,'a','audio','A')); at.add(TimelineClip('a2',str(b),0,2,2,'a','audio','B'))
            render_timeline(tl,out,width=320,height=240,transition='crossfade',fade_duration=.25)
            self.assertTrue(out.is_file())


    def test_source_srt_sidecar_is_burned_into_timeline_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp)/'captioned.mp4', Path(tmp)/'captioned-out.mp4'
            self._source(source, 'purple')
            source.with_suffix('.srt').write_text('1\n00:00:00,200 --> 00:00:01,500\nTimeline caption\n', encoding='utf-8')
            tl=Timeline(frame_rate=25); vt=TimelineTrack('v','video','VIDEO'); tl.add_track(vt)
            vt.add(TimelineClip('v1',str(source),0,2,0,'v','video','captioned'))
            render_timeline(tl,out,width=320,height=240)
            self.assertTrue(out.is_file())

    def test_smart_reframe_is_applied_when_requested(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp)/'face-source.mp4', Path(tmp)/'face-out.mp4'
            self._source(source, 'teal')
            tl=Timeline(frame_rate=25); vt=TimelineTrack('v','video','VIDEO'); tl.add_track(vt)
            vt.add(TimelineClip('v1',str(source),0,2,0,'v','video','Face clip'))
            with patch('clipforge.engine._smart_face_filter', return_value='scale=320:240:force_original_aspect_ratio=decrease,pad=320:240:(ow-iw)/2:(oh-ih)/2,setsar=1') as reframer:
                render_timeline(tl,out,width=320,height=240,smart_reframe=True)
            self.assertTrue(out.is_file())
            reframer.assert_called_once()

    def test_caption_track_label_selects_bold_pop_ass_style(self):
        from unittest.mock import patch
        original_run = subprocess.run
        captured = []
        def capture_run(args, *pargs, **kwargs):
            if isinstance(args, list) and '-filter_complex' in args:
                captured.append(args[args.index('-filter_complex')+1])
            return original_run(args, *pargs, **kwargs)
        with tempfile.TemporaryDirectory() as tmp:
            source, srt, out = Path(tmp)/'styled.mp4', Path(tmp)/'styled.srt', Path(tmp)/'styled-out.mp4'
            self._source(source, 'orange')
            srt.write_text('1\n00:00:00,200 --> 00:00:01,500\nBold caption\n', encoding='utf-8')
            tl=Timeline(frame_rate=25); vt=TimelineTrack('v','video','VIDEO'); tt=TimelineTrack('t','text','CAPTIONS')
            tl.add_track(vt); tl.add_track(tt)
            vt.add(TimelineClip('v1',str(source),0,2,0,'v','video','clip'))
            tt.add(TimelineClip('t1',str(srt),0,2,0,'t','text','Bold Pop captions'))
            with patch('clipforge.timeline_render.subprocess.run', side_effect=capture_run):
                render_timeline(tl,out,width=320,height=240,burn_captions=True)
            self.assertTrue(out.is_file())
        self.assertTrue(any('PrimaryColour=&H0000FFFF' in graph for graph in captured))
