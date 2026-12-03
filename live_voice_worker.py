"""Separate CPU-only Whisper Small; stdin/stdout JSON, no audio on disk."""
import argparse,base64,json,math,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;MODEL=ROOT/'live_voice_models'/'whisper'

def load():
    from faster_whisper import WhisperModel
    return WhisperModel(str(MODEL),device='cpu',compute_type='int8',cpu_threads=max(1,min(4,(os.cpu_count() or 2)//2)),num_workers=1,local_files_only=True)

def recognize(model,row):
    import numpy as np
    from scipy.signal import resample_poly
    data=base64.b64decode(row['pcm'],validate=True);rate=int(row['rate'])
    if not 8000<=rate<=192000 or not data or len(data)%2 or len(data)>rate*2*13:raise ValueError('Invalid audio')
    samples=np.frombuffer(data,dtype='<i2').astype(np.float32)/32768
    if rate!=16000:
        g=math.gcd(rate,16000);samples=resample_poly(samples,16000//g,rate//g).astype(np.float32)
    if len(samples)<8000 or float(np.sqrt(np.mean(samples**2)))<.003:return ''
    segments,info=model.transcribe(samples,language='ru',beam_size=1,best_of=1,temperature=0,condition_on_previous_text=False,without_timestamps=True,vad_filter=True,vad_parameters={'min_silence_duration_ms':350},max_new_tokens=96)
    parts=list(segments)
    if not parts or any(s.avg_logprob<-.75 or s.no_speech_prob>.45 or s.compression_ratio>2.4 for s in parts):return ''
    return ' '.join(s.text.strip() for s in parts).strip()[:500]

def setup():
    from faster_whisper.utils import download_model
    MODEL.mkdir(parents=True,exist_ok=True);download_model('small',output_dir=str(MODEL),use_auth_token=False)
    model=load()
    from faster_whisper.vad import get_vad_model
    get_vad_model();print('WHISPER SMALL READY',flush=True)

def serve():
    model=load()
    for line in sys.stdin.buffer:
        try:
            if len(line)>8_000_000:raise ValueError('Request too large')
            row=json.loads(line)
            if row.get('op')=='ping':result={'ok':True}
            elif row.get('op')=='transcribe':result={'ok':True,'text':recognize(model,row)}
            else:raise ValueError('Unknown op')
        except Exception as e:result={'ok':False,'error':type(e).__name__}
        print(json.dumps(result,ensure_ascii=True),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['setup','serve']);a=p.parse_args();(setup if a.action=='setup' else serve)()
