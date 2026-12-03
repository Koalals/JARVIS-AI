"""Optional local second-pass ASR and owner check. Vosk remains the wake gate."""
from __future__ import annotations
import atexit, base64, json, logging, os, queue, re, subprocess, threading, time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'voice_intelligence.json'
WORKER=ROOT/'jarvis_voice_worker.py'
PYTHON=ROOT/'.voice_venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
LOG=logging.getLogger(__name__)
_LOCK=threading.Lock()
_PROCESS=None
_RESULTS=None
_RETRY_AFTER=0.0
TITLE=re.compile(r'^(?P<verb>(?:включи|поставь|сыграй)\s+(?:мне\s+)?)(?P<english>английск(?:ий|ую)\s+)?(?P<kind>трек|песню|композицию|группу|исполнителя)\s+(?P<title>.+)$',re.I)


def config():
    if not CONFIG.exists(): return {'whisper':True,'owner_mode':'off'}
    try:
        value=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        if type(value.get('whisper')) is not bool or value.get('owner_mode') not in ('off','observe','enforce'): raise ValueError('invalid config')
        return value
    except Exception:
        LOG.warning('Voice Intelligence configuration invalid; voice commands blocked until fixed')
        return {'whisper':False,'owner_mode':'enforce'}


def stop_worker():
    global _PROCESS,_RESULTS
    proc=_PROCESS; _PROCESS=None; _RESULTS=None
    if proc is not None:
        try:
            if proc.poll() is None: proc.kill()
            proc.wait(timeout=2)
        except Exception: pass
        for s in (proc.stdin,proc.stdout):
            try: s.close()
            except Exception: pass

atexit.register(stop_worker)


def start_worker():
    global _PROCESS,_RESULTS
    if _PROCESS is not None and _PROCESS.poll() is None: return
    stop_worker()
    env=os.environ.copy(); env.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONUTF8='1',PYTHONUNBUFFERED='1')
    for k in ('HF_TOKEN','HUGGING_FACE_HUB_TOKEN','AIC_SDK_LICENSE'): env.pop(k,None)
    proc=subprocess.Popen([str(PYTHON),'-u',str(WORKER),'serve'],cwd=str(ROOT),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    results=queue.Queue()
    def read():
        try:
            for line in proc.stdout:
                results.put(line)
        finally: results.put(None)
    threading.Thread(target=read,daemon=True).start()
    _PROCESS=proc; _RESULTS=results


def request(op,data,rate,cancel,closed,english=False,timeout=12.0):
    global _RETRY_AFTER
    if not data or not rate or cancel.is_set() or closed.is_set() or time.monotonic()<_RETRY_AFTER:
        return None
    if len(data)>rate*48: return None
    with _LOCK:
        try:
            if cancel.is_set() or closed.is_set(): return None
            start_worker()
            payload=json.dumps({'op':op,'pcm':base64.b64encode(data).decode('ascii'),'rate':int(rate),'english':bool(english)}).encode('ascii')+b'\n'
            proc=_PROCESS; results=_RESULTS
            # A writer thread keeps a stuck pipe from preventing pause/close.
            write_error=[]
            def send():
                try: proc.stdin.write(payload); proc.stdin.flush()
                except Exception as exc: write_error.append(type(exc).__name__)
            writer=threading.Thread(target=send,daemon=True); writer.start()
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                if cancel.is_set() or closed.is_set():
                    stop_worker(); return None
                if write_error: raise RuntimeError('worker write failed')
                try: line=results.get(timeout=.1)
                except queue.Empty: continue
                if line is None: raise RuntimeError('worker exited')
                result=json.loads(line)
                if not result.get('ok'):
                    LOG.info('Voice %s unavailable: %s',op,str(result.get('error','unknown'))[:180]); return None
                return result
            raise TimeoutError('voice worker timeout')
        except Exception as exc:
            LOG.warning('Voice worker %s failed: %s',op,type(exc).__name__)
            stop_worker(); _RETRY_AFTER=time.monotonic()+10; return None


def timed_audio(details,tail,raw=None,title=None,pad=.12):
    if tail is None: return b''
    words=details.get('result',[])
    if not words: return b''
    if title is not None:
        norm=lambda s:re.findall(r'[^\W_]+',str(s).casefold().replace('ё','е'))
        tokens=norm(raw); suffix=norm(title)
        if not suffix or len(words)!=len(tokens) or tokens[-len(suffix):]!=suffix: return b''
        words=words[-len(suffix):]
    try:
        start=float(words[0]['start']); end=float(words[-1]['end'])
        return tail.section(max(0,start-pad),end+pad)
    except (KeyError,ValueError,TypeError,OverflowError): return b''


def safe_title(text):
    text=str(text or '').strip().strip('"“”').rstrip('.!?').strip()
    if not 2<=len(text)<=120 or not re.search(r'[a-zA-Z]{2}',text) or re.search(r'[а-яё]',text,re.I): return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 &'’.,/()!+\-:]*",text): return None
    if re.search(r'https?[:/]|www\.|\b(?:jarvis|send|delete|shutdown)\b',text,re.I): return None
    return text


class VoicePass:
    def __init__(self,rate,cancel,closed):
        self.rate=rate; self.cancel=cancel; self.closed=closed
        self.conf=config(); self.raw_tail=None
        if rate and self.conf['owner_mode']!='off':
            from jarvis_track_language import AudioTail
            self.raw_tail=AudioTail(rate)

    def push(self,data):
        if self.raw_tail is not None: self.raw_tail.push(data)

    def check(self,command,details):
        mode=self.conf['owner_mode']
        # A bare wake word only opens the listening window, it never authorizes the next utterance.
        if mode=='off' or command=='Джарвис': return True
        audio=timed_audio(details,self.raw_tail,pad=.16)
        result=request('verify',audio,self.rate,self.cancel,self.closed,timeout=10)
        matched=bool(result and result.get('matched') is True)
        LOG.info('Voice owner check: %s (%s)', 'match' if matched else 'no match', 'score '+str(result.get('score')) if result else 'unavailable or short')
        return matched or mode=='observe'

    def refine(self,command,corrected,raw,details,tail):
        if not self.conf['whisper'] or self.cancel.is_set() or self.closed.is_set(): return corrected
        m=TITLE.fullmatch(command)
        if not m: return corrected
        forced=bool(m['english'])
        title=m['title']
        # Preserve existing canonical aliases/playlist corrections. Never reinterpret volume or other commands.
        if corrected!=command and not forced: return corrected
        if not forced and not re.search(r'[а-яё]',title,re.I): return corrected
        if re.fullmatch(r'(?:мне нравится|следующий|предыдущий|случайный|вперемешку|музыку)(?:\s+.*)?',title,re.I): return corrected
        audio=timed_audio(details,tail,raw,title,pad=.08)
        result=request('transcribe',audio,self.rate,self.cancel,self.closed,english=forced,timeout=12)
        if not result: return corrected
        try:
            if not forced and (result.get('language')!='en' or not .60<=float(result.get('language_probability',0))<=1): return corrected
        except (TypeError,ValueError): return corrected
        candidate=safe_title(result.get('text'))
        if not candidate: return corrected
        LOG.info('Voice Intelligence: Whisper music title selected')
        return m['verb']+m['kind']+' '+candidate
