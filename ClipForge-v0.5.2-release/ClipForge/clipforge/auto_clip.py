"""Local-first orchestration for one-click AI auto-clipping (no Tk dependencies)."""
from __future__ import annotations
import math, struct, subprocess
from pathlib import Path
from typing import Callable
from .engine import (transcribe, make_candidates, save_transcript, load_transcript,
                     transcript_matches_source, require_ffmpeg, FILLER_PHRASES, SpeechSegment)
from .scenes import detect_scene_changes
from .timeline import Timeline, TimelineClip, TimelineTrack, TimelineHistory

Progress = Callable[[str, float], None]

def audio_rms_scores(source: str | Path, *, window: float = 0.5) -> list[tuple[float,float,float]]:
    """Return (start,end,RMS) windows decoded locally by FFmpeg."""
    if window <= 0 or not math.isfinite(window): raise ValueError('window must be positive')
    ffmpeg=require_ffmpeg()
    cmd=[ffmpeg,'-v','error','-i',str(source),'-vn','-ac','1','-ar','8000','-f','f32le','-']
    result=subprocess.run(cmd,capture_output=True,timeout=300,check=True)
    usable=len(result.stdout)//4
    if not usable: return []
    samples=struct.unpack('<'+('f'*usable),result.stdout[:usable*4])
    size=max(1,int(8000*window)); rows=[]
    for offset in range(0,usable,size):
        chunk=samples[offset:offset+size]
        if not chunk: continue
        rms=math.sqrt(sum(x*x for x in chunk)/len(chunk))
        rows.append((offset/8000,min(usable,offset+len(chunk))/8000,rms))
    return rows

def score_audio_peaks(candidates, rms_windows):
    values=[row[2] for row in rms_windows]
    ceiling=max(values,default=0.0)
    if ceiling <= 0: return candidates
    for candidate in candidates:
        peaks=[v for a,b,v in rms_windows if a < candidate.end and b > candidate.start]
        dynamic=(sum(peaks)/len(peaks))/ceiling if peaks else 0.0
        candidate.features['audio_energy']=round(dynamic,4)
        candidate.score=round(candidate.score + dynamic*3.0,3)
        candidate.reasons += ', audio energy' if dynamic else ''
    return candidates

def trim_word_ranges(segment: SpeechSegment, *, silence_gap: float=0.85) -> list[tuple[float,float]]:
    """Produce safe source ranges; boundaries are always word boundaries."""
    words=sorted((w for w in segment.words if w.word.strip() and math.isfinite(w.start)
                  and math.isfinite(w.end) and w.end>w.start),key=lambda w:w.start)
    if not words: return [(segment.start,segment.end)]
    filler=set(FILLER_PHRASES); kept=[]; skip=set()
    tokens=[w.word.lower().strip('.,!?;:') for w in words]
    for index in range(len(words)-1):
        phrase=tokens[index]+' '+tokens[index+1]
        if phrase in filler: skip.update((index,index+1))
    for index,w in enumerate(words):
        token=tokens[index]
        if index in skip or token in filler:
            if kept and kept[-1] is not None: kept.append(None)
            continue
        previous=next((item for item in reversed(kept) if item is not None),None)
        if previous is not None and w.start-previous.end > silence_gap and kept[-1] is not None:
            kept.append(None)
        kept.append(w)
    ranges=[]; start=end=None
    for w in kept:
        if w is None:
            if start is not None and end>start: ranges.append((start,end))
            start=end=None; continue
        if start is None: start=w.start
        end=w.end
    if start is not None and end>start: ranges.append((start,end))
    return ranges or [(segment.start,segment.end)]

def build_auto_timeline(source: str | Path, segments: list[SpeechSegment], *, count: int=5,
                        min_len: float=12, max_len: float=45, prompt: str='',
                        trim_silence: bool=False, preset: str='Clean',
                        progress: Progress | None=None, timeline: Timeline | None=None,
                        history: TimelineHistory | None=None, rms_windows=None,
                        scene_changes=None) -> tuple[Timeline,list]:
    """Select moments and append synced video/audio plus generated SRT caption tracks."""
    source=Path(source).resolve(); timeline=timeline or Timeline()
    def report(stage,fraction):
        if progress: progress(stage,fraction)
    report('Analyzing audio & scenes',.25)
    if rms_windows is None:
        try: rms_windows=audio_rms_scores(source)
        except Exception: rms_windows=[]
    if scene_changes is None:
        try: scene_changes=detect_scene_changes(source)
        except Exception: scene_changes=[]
    report('Selecting moments',.5)
    candidates=make_candidates(segments,min_len,max_len,prompt=prompt)
    score_audio_peaks(candidates,rms_windows or [])
    ranked=sorted(candidates,key=lambda c:c.score,reverse=True)
    selected=[]
    for candidate in ranked:
        if any(candidate.start < item.end and item.start < candidate.end for item in selected): continue
        start,end=candidate.start,candidate.end
        if scene_changes:
            near=[x for x in scene_changes if abs(x-start)<=1.0]
            if near: start=min(near,key=lambda x:abs(x-start))
            near=[x for x in scene_changes if abs(x-end)<=1.0 and x>start+min_len]
            if near: end=min(near,key=lambda x:abs(x-end))
        if end-start >= min_len: selected.append(type(candidate)(start,end,candidate.score,candidate.text,candidate.reasons,candidate.features))
        if len(selected)>=max(1,min(10,count)): break
    selected.sort(key=lambda c:c.start)
    if not selected: raise ValueError('No suitable speech moments found. Try a shorter minimum duration or another source.')
    tracks={t.kind:t for t in timeline.tracks}
    for kind,ident,name in [('video','video-1','VIDEO 1'),('audio','audio-1','AUDIO 1'),('text','text-1','CAPTIONS')]:
        if kind not in tracks:
            track=TimelineTrack(ident,kind,name); timeline.add_track(track); tracks[kind]=track
    report('Building timeline',.75)
    import tempfile
    from .engine import write_srt
    cursor=timeline.duration
    for index,candidate in enumerate(selected,1):
        matching=[s for s in segments if s.start<candidate.end and s.end>candidate.start]
        ranges=[]
        if trim_silence and matching:
            for seg in matching:
                ranges.extend(trim_word_ranges(seg))
            ranges=[(max(candidate.start,a),min(candidate.end,b)) for a,b in ranges if min(candidate.end,b)>max(candidate.start,a)]
            # Only use cleanup ranges if they preserve a useful amount of speech.
            if not ranges or sum(b-a for a,b in ranges)<min_len*.45: ranges=[(candidate.start,candidate.end)]
        else: ranges=[(candidate.start,candidate.end)]
        for part,(a,b) in enumerate(ranges,1):
            if b-a<.15: continue
            vid=f'autoclip-{index}-{part}-v'; aud=f'autoclip-{index}-{part}-a'
            tracks['video'].add(TimelineClip(vid,str(source),a,b,cursor,tracks['video'].id,'video',f'AI Clip {index}'))
            tracks['audio'].add(TimelineClip(aud,str(source),a,b,cursor,tracks['audio'].id,'audio',f'AI Audio {index}'))
            cues=[s for s in segments if s.start<b and s.end>a]
            with tempfile.NamedTemporaryFile('w',suffix='.srt',encoding='utf-8',delete=False) as handle:
                srt=Path(handle.name)
            write_srt(cues,a,b,srt)
            tracks['text'].add(TimelineClip(f'autoclip-{index}-{part}-t',str(srt),0,b-a,cursor,tracks['text'].id,'text',f'{preset} captions'))
            cursor += b-a
    report('Complete',1.0)
    return timeline,selected

def run_auto_clip(source: str | Path, *, model: str='base', device: str='cpu', compute_type: str='int8',
                  transcript_path: str | Path | None=None, **options):
    """Transcribe/reuse cache then build a timeline; safe to invoke in a worker thread."""
    source=Path(source).resolve(); cache=Path(transcript_path) if transcript_path else source.with_name(source.stem+'.transcript.json')
    progress=options.pop('progress',None)
    def report(stage,fraction):
        if progress: progress(stage,fraction)
    report('Transcribing',.02)
    if cache.is_file() and transcript_matches_source(cache,source): segments=load_transcript(cache)
    else:
        segments=transcribe(source,model,device,compute_type)
        save_transcript(segments,cache,source)
    return build_auto_timeline(source,segments,progress=progress,**options)
