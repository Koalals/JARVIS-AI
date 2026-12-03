"""Isolated local inference and explicit owner enrollment. No audio files are saved."""
from __future__ import annotations
import argparse, base64, contextlib, hashlib, json, math, os, sys, tempfile, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / 'models' / 'voice_intelligence'
CACHE = MODELS / 'whisper'
SPEAKER = 'wespeaker_en_voxceleb_resnet34.onnx'
SPEAKER_PATH = MODELS / SPEAKER
SPEAKER_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/' + SPEAKER
SPEAKER_SHA = '5ef208a9da1453335308a6b6f4e6dfbd7e183a38b604de0a57664f45d257fe94'
PROFILE = ROOT / 'voice_owner_profile.json'
CONFIG = ROOT / 'voice_intelligence.json'
WHISPER = 'base'
THRESHOLD = .60
MAX_SECONDS = 24


def atomic_json(path, value):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.voice_')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read_config():
    if not CONFIG.exists():
        return {'whisper': True, 'owner_mode': 'off'}
    obj = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    if not isinstance(obj, dict) or type(obj.get('whisper')) is not bool or obj.get('owner_mode') not in ('off','observe','enforce'):
        raise ValueError('Invalid voice_intelligence.json')
    return obj


def pcm_to_float(data, rate):
    import numpy as np
    from scipy.signal import resample_poly
    if not isinstance(rate,int) or not 16000 <= rate <= 192000 or not data or len(data)%2 or len(data)>2*rate*MAX_SECONDS:
        raise ValueError('Invalid PCM input')
    samples = np.frombuffer(data, dtype='<i2').astype(np.float32)/32768.0
    if rate != 16000:
        gcd=math.gcd(rate,16000)
        samples=resample_poly(samples,16000//gcd,rate//gcd).astype(np.float32)
    return np.ascontiguousarray(samples)


def speech_only(samples):
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    # Enrollment and verification use the same speech/silence filter.
    stamps = get_speech_timestamps(samples, VadOptions(min_speech_duration_ms=160, min_silence_duration_ms=180, speech_pad_ms=100))
    parts=[samples[int(x['start']):int(x['end'])] for x in stamps]
    if not parts:
        raise ValueError('No speech detected')
    return np.ascontiguousarray(np.concatenate(parts), dtype=np.float32)


def unit(v):
    import numpy as np
    v=np.asarray(v,dtype=np.float32)
    if v.ndim!=1 or not np.isfinite(v).all() or v.size<8 or v.size>4096:
        raise ValueError('Invalid embedding')
    norm=float(np.linalg.norm(v))
    if not math.isfinite(norm) or norm<1e-8:
        raise ValueError('Empty embedding')
    return v/norm


class Engine:
    def __init__(self):
        self.whisper=None
        self.speaker=None

    def load_whisper(self):
        if self.whisper is None:
            from faster_whisper import WhisperModel
            if not all((CACHE/name).is_file() for name in ('model.bin','config.json','tokenizer.json')):
                raise ValueError('Whisper model files missing')
            self.whisper=WhisperModel(str(CACHE), device='cpu', compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
        return self.whisper

    def load_speaker(self):
        if self.speaker is None:
            import sherpa_onnx
            cfg=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(SPEAKER_PATH),num_threads=1,debug=False,provider='cpu')
            if not cfg.validate():
                raise RuntimeError('Invalid speaker model config')
            self.speaker=sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        return self.speaker

    def embed(self,samples,min_seconds=1.0):
        import numpy as np
        samples=speech_only(samples)
        if len(samples)<16000*min_seconds or np.sqrt(np.mean(samples**2))<.002:
            raise ValueError('Speech sample too short or too quiet')
        extractor=self.load_speaker()
        stream=extractor.create_stream()
        stream.accept_waveform(sample_rate=16000,waveform=samples)
        stream.input_finished()
        if not extractor.is_ready(stream):
            raise ValueError('Not enough speaker frames')
        return unit(extractor.compute(stream))

    def verify(self,samples):
        import numpy as np
        profile=json.loads(PROFILE.read_text(encoding='utf-8'))
        if profile.get('model')!=SPEAKER or profile.get('schema')!=1:
            raise ValueError('Wrong owner profile model')
        center=unit(profile['embedding'])
        score=float(np.dot(center,self.embed(samples)))
        if not math.isfinite(score):
            raise ValueError('Invalid score')
        return {'matched': score>=THRESHOLD, 'score':round(score,4)}

    def transcribe(self,samples,forced_english=False):
        samples=speech_only(samples)
        if len(samples)<5600:
            return {'text':'','confidence':None}
        model=self.load_whisper()
        segments, info=model.transcribe(samples,language='en' if forced_english else None,task='transcribe',beam_size=3,best_of=1,temperature=0,condition_on_previous_text=False,without_timestamps=True,vad_filter=False,max_new_tokens=48)
        parts=list(segments)
        text=' '.join(s.text.strip() for s in parts).strip()
        if not parts or any(s.avg_logprob<-.75 or s.no_speech_prob>.45 or s.compression_ratio>2.4 for s in parts):
            return {'text':'','confidence':None}
        return {'text':text[:200], 'confidence':round(min(s.avg_logprob for s in parts),3), 'language':info.language, 'language_probability':float(info.language_probability)}


def setup():
    MODELS.mkdir(parents=True,exist_ok=True)
    from faster_whisper.utils import download_model
    print('Downloading multilingual Whisper Base (one time)...',flush=True)
    download_model(WHISPER,output_dir=str(CACHE),use_auth_token=False)
    if not SPEAKER_PATH.exists() or hashlib.sha256(SPEAKER_PATH.read_bytes()).hexdigest()!=SPEAKER_SHA:
        print('Downloading speaker embedding model...',flush=True)
        fd,name=tempfile.mkstemp(dir=MODELS,prefix='.speaker_')
        os.close(fd)
        try:
            with urllib.request.urlopen(SPEAKER_URL,timeout=60) as src, open(name,'wb') as dst:
                total=0
                while block:=src.read(1024*1024):
                    total+=len(block)
                    if total>40*1024*1024: raise ValueError('Unexpected model size')
                    dst.write(block)
            if hashlib.sha256(Path(name).read_bytes()).hexdigest()!=SPEAKER_SHA:
                raise ValueError('Speaker model checksum mismatch')
            os.replace(name,SPEAKER_PATH)
        finally:
            Path(name).unlink(missing_ok=True)
    os.environ['HF_HUB_OFFLINE']='1'
    eng=Engine()
    eng.load_whisper(); eng.load_speaker()
    from faster_whisper.vad import get_vad_model
    get_vad_model()
    print('VOICE MODELS READY',flush=True)


def record():
    import sounddevice as sd
    import numpy as np
    device=None
    try:
        settings=json.loads((ROOT/'settings.json').read_text(encoding='utf-8'))
        saved=settings.get('microphone','')
        hosts=sd.query_hostapis()
        matches=[i for i,d in enumerate(sd.query_devices()) if d['max_input_channels']>0 and saved in (d['name'], f"{d['name']} [{hosts[d['hostapi']]['name']}] #{i}")]
        if len(matches)==1: device=matches[0]
    except (OSError,ValueError,TypeError,KeyError,IndexError): pass
    info=sd.query_devices(device,'input')
    print('Microphone:',info['name'],flush=True)
    rates=dict.fromkeys([16000,int(info['default_samplerate']),48000,44100])
    last=None
    for rate in rates:
        if not 16000<=rate<=192000: continue
        try:
            sd.check_input_settings(device=device,channels=1,dtype='int16',samplerate=rate)
            with sd.RawInputStream(device=device,samplerate=rate,channels=1,dtype='int16') as stream:
                print('Говори сейчас (6 секунд).',flush=True)
                data=bytearray()
                for _ in range(60):
                    block,overflow=stream.read(rate//10)
                    if overflow: raise RuntimeError('Переполнение микрофона')
                    data.extend(block)
            return pcm_to_float(bytes(data),rate)
        except Exception as exc:
            last=exc
    raise RuntimeError('Не удалось записать микрофон: '+str(last))


PHRASES=[
    'Джарвис, включи музыку и поставь громкость на пятьдесят.',
    'Сегодня я хочу сыграть несколько матчей и послушать музыку.',
    'Джарвис, напомни мне о лесных лагерях в следующую минуту.',
    'Покажи погоду, открой браузер и найди нужную песню.',
    'Я записываю свой голос обычным темпом и без посторонних людей.',
    'Джарвис, проверь мою голосовую команду и ответь готово.',
]


def enroll():
    import numpy as np
    print('Записывай только СВОЙ голос, отключи музыку и Discord. Аудио не сохраняется.\nСохраняется локальный голосовой вектор (биометрические данные, без шифрования).')
    if input('Введи YES, чтобы согласиться: ').strip()!='YES': return
    engine=Engine(); engine.load_speaker()
    vectors=[]
    for phrase in PHRASES:
        for attempt in range(3):
            input('\nНажми Enter, затем произнеси: '+phrase+'\n')
            try:
                vec=engine.embed(record(),min_seconds=2.0)
                vectors.append(vec); print('Образец принят.'); break
            except ValueError as exc: print('Образец отклонён:',exc)
        else: raise RuntimeError('Недостаточно пригодных образцов; старый профиль сохранён')
    center=unit(np.mean(vectors[:5],axis=0))
    scores=[float(np.dot(v,center)) for v in vectors]
    print('Сходство контрольного образца:',round(scores[-1],3),'порог:',THRESHOLD)
    if min(scores)<THRESHOLD:
        raise RuntimeError('Образцы недостаточно согласованы. Повтори запись в тишине; старый профиль сохранён.')
    config=read_config(); config['owner_mode']='observe'
    atomic_json(PROFILE,{'schema':1,'model':SPEAKER,'embedding':center.tolist()})
    atomic_json(CONFIG,config)
    print('VOICE PROFILE OK — режим проверки без блокировки. Запусти TEST_VOICE.cmd, затем ENABLE_OWNER.cmd для блокировки.')


def test_voice():
    eng=Engine(); input('Нажми Enter, произнеси обычную команду в течение 6 секунд. Действия выполняться не будут. ')
    samples=record()
    if PROFILE.exists():
        try: print('Owner:',eng.verify(samples))
        except Exception as exc: print('Owner check failed:',str(exc))
    print('Whisper:',eng.transcribe(samples))


def serve():
    eng=Engine()
    out=sys.stdout
    # Libraries may print messages; keep protocol lines separate.
    with contextlib.redirect_stdout(sys.stderr):
        for line in sys.stdin:
            try:
                req=json.loads(line)
                if req.get('op') not in ('verify','transcribe'): raise ValueError('Unknown operation')
                data=base64.b64decode(req['pcm'],validate=True)
                samples=pcm_to_float(data,req['rate'])
                result=eng.verify(samples) if req['op']=='verify' else eng.transcribe(samples,req.get('english') is True)
                reply={'ok':True,**result}
            except Exception as exc:
                reply={'ok':False,'error':type(exc).__name__+': '+str(exc)[:160]}
            out.write(json.dumps(reply,ensure_ascii=True,allow_nan=False)+'\n'); out.flush()


def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['setup','serve','enroll','test','status','enable','disable','whisper-on','whisper-off','delete-profile']); a=p.parse_args()
    try:
        if a.mode=='setup': setup(); return 0
        os.environ['HF_HUB_OFFLINE']='1'; os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
        if a.mode=='serve': serve(); return 0
        if a.mode=='enroll': enroll(); return 0
        if a.mode=='test': test_voice(); return 0
        conf=read_config()
        if a.mode=='enable':
            if not PROFILE.exists(): raise ValueError('Сначала ENROLL_VOICE.cmd')
            profile=json.loads(PROFILE.read_text(encoding='utf-8'))
            if profile.get('schema')!=1 or profile.get('model')!=SPEAKER: raise ValueError('Несовместимый профиль')
            unit(profile['embedding']); Engine().load_speaker(); conf['owner_mode']='enforce'
        elif a.mode=='disable': conf['owner_mode']='off'
        elif a.mode=='whisper-on': conf['whisper']=True
        elif a.mode=='whisper-off': conf['whisper']=False
        elif a.mode=='delete-profile':
            if input('Введи DELETE для удаления локального голосового профиля: ')!='DELETE': return 0
            conf['owner_mode']='off'; atomic_json(CONFIG,conf); PROFILE.unlink(missing_ok=True)
        elif a.mode=='status':
            eng=Engine(); eng.load_whisper(); eng.load_speaker()
        if a.mode!='status': atomic_json(CONFIG,conf)
        print('VOICE STATUS:',json.dumps({**conf,'profile_exists':PROFILE.exists()},ensure_ascii=False))
        return 0
    except Exception as exc:
        print('VOICE FAILED:',str(exc),file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())
