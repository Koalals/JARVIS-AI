"""Local neural speech; no audio is uploaded. All models optional."""
from __future__ import annotations
import json, logging, os, queue, re, threading, time
from collections import deque
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MODELS=ROOT/'ultron_models'
LOG=logging.getLogger('ultron')
_voice=None; _vad=None; _lock=threading.Lock(); _ref_lock=threading.Lock(); _ref=deque(maxlen=400)

def gaming():
    try:
        from ultron_core import settings
        return settings()['gaming']
    except Exception: return False

def voice():
    global _voice
    with _lock:
        if _voice is None:
            from piper import PiperVoice
            _voice=PiperVoice.load(MODELS/'ru_RU-dmitri-medium.onnx',use_cuda=False)
        return _voice

def resample(data,rate,target=16000):
    import numpy as np
    a=np.frombuffer(data,dtype='<i2')
    if rate==target:return a.copy()
    if len(a)==0:return a.copy()
    n=round(len(a)*target/rate)
    return np.interp(np.arange(n)*rate/target,np.arange(len(a)),a).astype(np.int16)

def record_reference(pcm, t):
    with _ref_lock:_ref.append((t,pcm.copy()))

def reference(t,n):
    import numpy as np
    result=np.zeros(n,dtype=np.int16)
    with _ref_lock: refs=list(_ref)
    for start,a in refs:
        i=round((start-t)*16000); lo=max(0,i); hi=min(n,i+len(a))
        if lo<hi:result[lo:hi]=a[lo-i:hi-i]
    return result

def play_pcm(data,rate,cancel,closed):
    import sounddevice as sd
    import numpy as np
    target=16000
    try:sd.check_output_settings(channels=1,samplerate=target,dtype='int16')
    except Exception:target=int(sd.query_devices(None,'output')['default_samplerate'])
    pcm=resample(data,rate,target);pos=0;finished=threading.Event()
    def cb(out,frames,timing,status):
        nonlocal pos
        if cancel.is_set() or closed.is_set():raise sd.CallbackAbort
        a=np.zeros(frames,dtype=np.int16);count=min(frames,len(pcm)-pos)
        if count:a[:count]=pcm[pos:pos+count];pos+=count
        out[:]=a.tobytes()
        dac=time.monotonic()+float(timing.outputBufferDacTime-timing.currentTime)
        record_reference(resample(a.tobytes(),target),dac)
        if pos>=len(pcm):raise sd.CallbackStop
    try:
        with sd.RawOutputStream(samplerate=target,blocksize=max(160,target//50),channels=1,dtype='int16',callback=cb,finished_callback=finished.set):
            deadline=time.monotonic()+len(pcm)/target+5
            while not finished.wait(.02):
                if cancel.is_set() or closed.is_set():break
                if time.monotonic()>deadline:raise TimeoutError('Piper playback timed out')
        return bool(pos) or cancel.is_set() or closed.is_set()
    except Exception:
        LOG.exception('Piper audio device unavailable')
        return bool(pos)

def speak(text,cancel,closed):
    # Distinguish failure before playback from partial playback; never repeat partial audio.
    started=False
    try:
        for chunk in voice().synthesize(text):
            if cancel.is_set() or closed.is_set():return True
            if chunk.sample_channels!=1 or chunk.sample_width!=2:raise ValueError('unsupported Piper audio format')
            played=play_pcm(chunk.audio_int16_bytes,chunk.sample_rate,cancel,closed)
            if not played:return started
            started=True
        return True
    except Exception:
        LOG.exception('Piper unavailable; SAPI fallback if no playback started')
        return started

class Silero:
    def __init__(self):
        global _vad
        import numpy as np
        import onnxruntime as ort
        with _lock:
            if _vad is None:
                opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
                _vad=ort.InferenceSession(str(MODELS/'silero_vad.onnx'),sess_options=opt,providers=['CPUExecutionProvider'])
        self.np=np;self.reset()
    def reset(self):
        np=self.np;self.state=np.zeros((2,1,128),np.float32);self.context=np.zeros((1,64),np.float32);self.pending=np.zeros(0,np.float32);self.speech=0;self.silence=0
    def feed(self,data,rate):
        np=self.np;self.pending=np.concatenate((self.pending,resample(data,rate).astype(np.float32)/32768))
        while len(self.pending)>=512:
            x=np.concatenate((self.context,self.pending[:512].reshape(1,-1)),axis=1);self.pending=self.pending[512:]
            out,self.state=_vad.run(None,{'input':x,'state':self.state,'sr':np.array(16000,dtype=np.int64)})
            self.context=x[:,-64:].copy();p=float(out.reshape(-1)[0])
            if p>=.55:self.speech+=512;self.silence=0
            elif p<=.35:self.silence+=512
            else:self.silence=0
        return self.speech>=6400 and self.silence>=10400

class Endpoint:
    """Early endpoint only for explicit factual questions, never actions/wake/stop.
    Existing ASR, word timestamps, owner check and Quail are preserved."""
    def __init__(self,recognizer,rate,armed):
        self.r=recognizer;self.rate=rate;self.armed=armed;self.forced=None;self.disabled=False
        try:self.vad=Silero() if armed and rate and not gaming() else None
        except Exception:self.vad=None;LOG.warning('Silero unavailable; Vosk endpoint retained')
    def __getattr__(self,k):return getattr(self.r,k)
    def AcceptWaveform(self,data):
        if self.r.AcceptWaveform(data):
            if self.vad:self.vad.reset()
            return True
        if not self.vad or self.disabled:return False
        try:
            if not self.vad.feed(data,self.rate):return False
            from jarvis_ai import PLAIN_QUESTION,normalize
            from command_router import WAKE,is_interrupt
            p=json.loads(self.r.PartialResult()).get('partial','').strip()
            if WAKE.match(p) or is_interrupt(p) or len(p.split())<3 or not PLAIN_QUESTION.match(normalize(p)):return False
            # Do not force-finalize if the owner profile requires accurate full ASR timing.
            try:
                from jarvis_voice_intelligence import config
                if config()['owner_mode']!='off':return False
            except ImportError:pass
            self.forced=self.r.FinalResult();self.disabled=True
            final=json.loads(self.forced).get('text','')
            if not (PLAIN_QUESTION.match(normalize(final)) or is_interrupt(final)):
                self.forced=json.dumps({'text':''})
                self.r.Reset()
            return True
        except Exception:self.disabled=True;LOG.exception('Silero endpoint disabled for this capture');return False
    def Result(self):
        if self.forced is not None:
            result=self.forced;self.forced=None;return result
        return self.r.Result()

def stop_monitor(self,device_id,finished,ready,fallback=None):
    """Use actual Piper render PCM as AEC reference, not microphone-only noise suppression."""
    from command_router import STOP_GRAMMAR,is_interrupt
    from speech_input import open_input
    import sounddevice as sd
    from vosk import KaldiRecognizer
    try:
        import numpy as np
        from pywebrtc_audio import AudioProcessor
        ap=AudioProcessor(sample_rate=16000,echo_cancellation=True,noise_suppression=False,auto_gain_control=False,stream_delay_ms=0)
        chunks=queue.Queue(maxsize=60)
        def callback(data,frames,timing,status):
            t=time.monotonic()+float(timing.inputBufferAdcTime-timing.currentTime)
            item=(bytes(data),t)
            try:chunks.put_nowait(item)
            except queue.Full:
                try:chunks.get_nowait();chunks.put_nowait(item)
                except (queue.Full,queue.Empty):pass
        with open_input(sd,device_id,callback) as rate:
            rec=KaldiRecognizer(self.model,16000,json.dumps(STOP_GRAMMAR,ensure_ascii=False));ready.set()
            while not finished.is_set() and not self.closed.is_set():
                try:data,t=chunks.get(timeout=.1)
                except queue.Empty:continue
                near=resample(data,rate);far=reference(t,len(near));n=len(near)//160*160
                if not n:continue
                try:clean=ap.process(near[:n],far[:n]).astype(np.int16).tobytes()
                except Exception:clean=near.tobytes()
                if rec.AcceptWaveform(clean) and is_interrupt(json.loads(rec.Result()).get('text','')) and not finished.is_set() and not self.closed.is_set():
                    self._live_active.clear();self.speech_cancel.set();self.events.put(('live_sleep',None));break
    except Exception:
        LOG.exception('AEC monitor failed')
        if fallback and not finished.is_set() and not self.speech_cancel.is_set():return fallback(self,device_id,finished,ready)
        self.events.put(('interrupt_unavailable',None))
    finally:ready.set()
