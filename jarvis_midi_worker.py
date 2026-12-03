"""Isolated MIDI-GPT worker, no arbitrary prompts or shell commands."""
import sys,json,random
from pathlib import Path

def main():
    import mido, torch
    from midigpt import Score,Track,Bar
    from midigpt.inference import InferenceEngine,GenerationRequest,InferenceConfig,TrackPrompt
    path=Path(sys.argv[1]);bars=int(sys.argv[2]);seed=int(sys.argv[3]);random.seed(seed);torch.manual_seed(seed)
    if bars not in (4,8,16):raise ValueError('4/8/16 bars only')
    engine=InferenceEngine.from_pretrained('yellow_medium');notes=[]
    for b in range(0,bars,4):
        score=Score(tracks=[Track(bars=[Bar() for _ in range(4)])])
        result=engine.session(score,GenerationRequest(tracks=[TrackPrompt(id=0,bars=[0,1,2,3])],config=InferenceConfig(model_dim=4,mask_mode='attention'))).run()
        midi=path.with_suffix('.mid');result.to_midi(str(midi));song=mido.MidiFile(midi);scale=480/song.ticks_per_beat
        for tr in song.tracks:
            tick=0;active={}
            for msg in tr:
                tick+=msg.time
                if msg.type=='note_on' and msg.velocity>0:active.setdefault((msg.channel,msg.note),[]).append((tick,msg.velocity))
                elif msg.type in ('note_off','note_on'):
                    queue=active.get((msg.channel,msg.note),[])
                    if queue:
                        start,v=queue.pop(0);at=round(start*scale);dur=round((tick-start)*scale)
                        if 0<=at<7680 and dur>0:notes.append([b*1920+at,msg.note,min(dur,7680-at),v])
        midi.unlink(missing_ok=True)
    path.write_text(json.dumps(notes),encoding='utf-8')
if __name__=='__main__':main()
