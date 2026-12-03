"""Model downloads are explicit installation actions; runtime is offline."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, tempfile, urllib.request, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MODELS=ROOT/'ultron_models'
PIPER='https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/ru/ru_RU/dmitri/medium/'
E5='https://huggingface.co/intfloat/multilingual-e5-small/resolve/main/onnx/'
SILERO='https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2/src/silero_vad/data/silero_vad.onnx'

def check_hash(path,expected):
    if not expected:return path.stat().st_size>10000
    alg,digest=expected.split(':',1);h=hashlib.new(alg)
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()==digest

def download(url,path,expected=None,max_size=550_000_000):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and check_hash(path,expected):return
    tmp=path.with_suffix(path.suffix+'.part');size=0
    try:
        print('Downloading',path.name,flush=True)
        req=urllib.request.Request(url,headers={'User-Agent':'Jarvis-Ultron-Setup/1.0'})
        with urllib.request.urlopen(req,timeout=60) as response,tmp.open('wb') as out:
            if not response.geturl().startswith('https://'):raise ValueError('insecure redirect')
            while True:
                chunk=response.read(1024*1024)
                if not chunk:break
                size+=len(chunk)
                if size>max_size:raise ValueError('Model exceeds size limit')
                out.write(chunk)
        if not check_hash(tmp,expected):raise ValueError('Model hash mismatch: '+path.name)
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def models(name):
    if name=='piper':
        download(PIPER+'ru_RU-dmitri-medium.onnx',MODELS/'ru_RU-dmitri-medium.onnx','md5:589ccc91745a1e2353508ff62c5941b7',70_000_000)
        download(PIPER+'ru_RU-dmitri-medium.onnx.json',MODELS/'ru_RU-dmitri-medium.onnx.json','md5:4eaf0d090190ecb8d958d40c76fd85e8',50_000)
        from ultron_audio import voice
        chunks=list(voice().synthesize('Джарвис на связи.'))
        assert chunks and all(c.audio_int16_bytes for c in chunks)
    elif name=='vad':
        download(SILERO,MODELS/'silero_vad.onnx',max_size=10_000_000)
        from ultron_audio import Silero
        v=Silero();assert not v.feed(bytes(16000*2),16000)
    elif name=='semantic':
        download(E5+'model.onnx',MODELS/'e5'/'model.onnx','sha256:ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665')
        download(E5+'tokenizer.json',MODELS/'e5'/'tokenizer.json','sha256:0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39',30_000_000)
        from ultron_memory import vectors
        v=vectors(['query: какая музыка','passage: музыка и песни']);assert v.shape==(2,384)
    elif name=='aec':
        import numpy as np
        from pywebrtc_audio import AudioProcessor
        a=AudioProcessor(sample_rate=16000,echo_cancellation=True,noise_suppression=False,auto_gain_control=False,stream_delay_ms=0)
        assert a.process(np.zeros(320,np.int16),np.zeros(320,np.int16)).shape==(320,)
    elif name=='system':
        import psutil
        assert psutil.virtual_memory().total>0
    else:raise ValueError('Unknown model')
    print(name.upper(),'MODEL CHECK OK',flush=True)

def runtime_path():
    site=ROOT/'.ultron_venv'/('Lib/site-packages' if os.name=='nt' else ('lib/python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor)+'/site-packages'))
    if site.is_dir():sys.path.append(str(site))

def diagnostic():
    from ultron_core import settings
    print('ULTRON SETTINGS:',json.dumps(settings()))
    print('Python:',sys.version.split()[0])
    print('RAM and CPU:')
    try:
        import psutil
        print('RAM GB:',round(psutil.virtual_memory().total/1e9,1),'CPU logical:',psutil.cpu_count())
    except ImportError:print('psutil unavailable')
    for path in ('ru_RU-dmitri-medium.onnx','ru_RU-dmitri-medium.onnx.json','silero_vad.onnx','e5/model.onnx','e5/tokenizer.json'):
        f=MODELS/path;print(path, 'present' if f.is_file() else 'missing')
    for name in ('piper','onnxruntime','pywebrtc_audio','tokenizers','numpy','sounddevice','psutil'):
        try:__import__(name);print(name,'IMPORT OK')
        except Exception as exc:print(name,'FAILED',type(exc).__name__)
    try:
        import jarvis_ai
        import http.client
        c=http.client.HTTPConnection('127.0.0.1',11434,timeout=3);c.request('GET','/api/tags');r=c.getresponse();data=json.loads(r.read(2_000_000));c.close()
        print('Ollama available:',r.status==200,'Configured model present:',any(m.get('name')==jarvis_ai.MODEL for m in data.get('models',[])))
    except Exception:print('Ollama unavailable')
    for name in ('jarvis_voice_intelligence.py','jarvis_quail.py','jarvis_dota_stacks.py','jarvis_snacks.py','telegram_dota_invite.py'):
        print(name,'present' if (ROOT/name).exists() else 'missing')

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['piper','vad','semantic','aec','system','check','voice']);args=ap.parse_args();runtime_path()
    try:
        if args.action=='check':diagnostic()
        elif args.action=='voice':
            from ultron_audio import speak
            import threading
            if not speak('Джарвис. Новый голос готов к работе.',threading.Event(),threading.Event()):raise RuntimeError('Piper playback failed')
            print('Playback completed. Confirm that you heard the voice.')
        else:models(args.action)
    except Exception as e:print('ULTRON CHECK FAILED:',type(e).__name__,str(e)[:250]);raise SystemExit(1)
