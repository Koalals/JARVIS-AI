"""Local conversational upgrade. Never routes actions, never sends audio off-PC."""
from __future__ import annotations
import atexit, base64, json, logging, os, queue, re, subprocess, threading, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MODEL='qwen3:4b-instruct'
CONFIG=ROOT/'live_voice_settings.json'
VOICE=ROOT/'ultron_models'/'ru_RU-ruslan-medium.onnx'
WORKER=ROOT/'live_voice_worker.py'
PYTHON=ROOT/'.live_voice_venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
LOG=logging.getLogger('jarvis.liveplus')
# Deliberately narrow: never classify device, file, payment or skill requests as new chat commands.
CHAT=re.compile(r'^(?:как дела\b|как настроение\b|как ты\b|как думаешь\b|что думаешь\b|что ты думаешь\b|как считаешь\b|что скажешь\b|а почему\b|а как\b|а что если\b|а если\b|а дальше\b|продолжай\b|расскажи подробнее\b|расскажи что-нибудь\b|давай обсудим\b|мне кажется\b|мне (?:грустно|весело|скучно|интересно)\b|я думаю\b|я считаю\b|сегодня я\b|мне интересно\b|можешь объяснить\b|можешь рассказать\b|как это\b|зачем\b|почему\b|что такое\b|расскажи о\b|объясни\b|вопрос[ :]+)',re.I)
SPECIAL=re.compile(r'\b(?:помнишь|вспомни|раньше|прошл[а-я]+ разговор|говорил[аи]? тебе|python|javascript|rust|sql|код|программирование)\b',re.I)
# Only conversational phrases are eligible for ASR replacement. If uncertain, preserve Vosk.
DISALLOWED=re.compile(r'\b(?:открой|закрой|удали|выключи|включи|запусти|отправь|купи|оплати|протокол|создай|установи|нажми|запомни|забудь|хватит|стоп|замолчи|джарвис|jarvis|нейросеть)\b',re.I)
CTX=threading.local()
ACTION_INTENT=re.compile(r'^(?:ии\b|нейросеть\b|(?:пожалуйста |будь добр )?(?:откро\w*|закро\w*|запусти\w*|включи\w*|выключи\w*|удали\w*|сделай\w*|создай\w*|напиши\w*|найди\w*|ищи\w*|поищи\w*|проверь\w*|покажи\w*|установи\w*|нажми\w*|запомни\w*|забудь\w*|научись\w*|отправь\w*|перешли\w*|поставь\w*|выбери\w*|добавь\w*|закажи\w*|купи\w*|оплати\w*|останови\w*|отмени\w*|перезагрузи\w*|выведи\w*|перейди\w*|скачай\w*|сохрани\w*|измени\w*|редактируй\w*|протокол\b|навык\b|пикни\w*|хочу (?:поиграть|сыграть|в дот)|давай (?:поиграем|сыграем)))',re.I)
_LOCK=threading.Lock(); _PROCESS=None; _RESULTS=None; _RETRY=0.; _VOICE_LOCK=threading.Lock(); _VOICE=None

from functools import lru_cache

@lru_cache(maxsize=1)
def _read_settings(path, identity):
    default={'chat':True,'whisper':True,'voice':'ruslan','keep_alive':'45s','model':MODEL}
    try:
        raw=json.loads(path.read_text(encoding='utf-8-sig'))
        if isinstance(raw,dict):
            for k in ('chat','whisper'):
                if type(raw.get(k)) is bool:default[k]=raw[k]
            if raw.get('voice') in ('ruslan','original'):default['voice']=raw['voice']
            if raw.get('keep_alive') in ('0s','45s','2m'):default['keep_alive']=raw['keep_alive']
            if raw.get('model') in (MODEL,'qwen3:1.7b'):default['model']=raw['model']
    except (OSError,ValueError,TypeError):pass
    return default

def settings():
    try:
        try:
            st=CONFIG.stat();identity=(st.st_mtime_ns,st.st_ctime_ns,st.st_size,st.st_ino)
        except OSError:
            identity=None
        return _read_settings(CONFIG,identity).copy()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.settings', _ul2_error)
        raise

def safe_chat(s):
    try:
        return isinstance(s,str) and 4<=len(s)<=500 and bool(CHAT.match(s.strip().lower().replace('ё','е'))) and not DISALLOWED.search(s)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.safe_chat', _ul2_error)
        raise

def stop_worker():
    try:
        global _PROCESS,_RESULTS
        p=_PROCESS;_PROCESS=None;_RESULTS=None
        if p:
            try:p.kill();p.wait(timeout=2)
            except Exception:pass
            for f in (p.stdin,p.stdout):
                try:f.close()
                except Exception:pass
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.stop_worker', _ul2_error)
        raise
atexit.register(stop_worker)

def start_worker():
    try:
        global _PROCESS,_RESULTS
        if _PROCESS and _PROCESS.poll() is None:return
        stop_worker();env=os.environ.copy();env.update(PYTHONUTF8='1',HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1')
        for key in ('HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(key,None)
        p=subprocess.Popen([str(PYTHON),'-u',str(WORKER),'serve'],cwd=ROOT,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        q=queue.Queue()
        def read():
            try:
                for line in p.stdout:q.put(line)
            finally:q.put(None)
        threading.Thread(target=read,daemon=True).start();_PROCESS=p;_RESULTS=q
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.start_worker', _ul2_error)
        raise

def worker_request(payload,cancel,closed,timeout=5):
    try:
        global _RETRY
        if cancel.is_set() or closed.is_set() or time.monotonic()<_RETRY:return None
        if not _LOCK.acquire(timeout=.05):return None
        try:
            start_worker();p=_PROCESS;q=_RESULTS;errors=[]
            def write():
                try:p.stdin.write(json.dumps(payload).encode('ascii')+b'\n');p.stdin.flush()
                except Exception as e:errors.append(str(e))
            threading.Thread(target=write,daemon=True).start();end=time.monotonic()+timeout
            while time.monotonic()<end:
                if cancel.is_set() or closed.is_set():stop_worker();return None
                if errors:raise RuntimeError('ASR write failed')
                try:line=q.get(timeout=.05)
                except queue.Empty:continue
                if line is None:raise RuntimeError('ASR process exited')
                row=json.loads(line)
                return row if row.get('ok') else None
            raise TimeoutError('ASR time budget exceeded')
        except Exception as e:
            LOG.info('Live Whisper unavailable: %s',type(e).__name__);stop_worker();_RETRY=time.monotonic()+30;return None
        finally:_LOCK.release()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.worker_request', _ul2_error)
        raise

def refine(command,raw,details,tail,rate,armed,cancel,closed):
    """After Vosk wake/stop/owner validation, only refine low-confidence chat."""
    try:
        try:
            from command_router import WAKE,is_interrupt
            import ultron_core as u
            if not armed or not settings()['whisper'] or u.settings()['gaming'] or not tail or not rate or WAKE.match(raw) or is_interrupt(command) or command!=raw or not safe_chat(command):return command
            words=details.get('result',[])
            if len(words)<3 or sum(float(x['conf']) for x in words)/len(words)>=.88:return command
            start=float(words[0]['start']);end=float(words[-1]['end'])
            if not .65<=end-start<=12:return command
            pcm=tail.section(max(0,start-.08),end+.08)
            if not pcm:return command
            result=worker_request({'op':'transcribe','pcm':base64.b64encode(pcm).decode('ascii'),'rate':int(rate)},cancel,closed)
            if not result or cancel.is_set() or closed.is_set():return command
            candidate=str(result.get('text','')).strip()
            if not safe_chat(candidate) or is_interrupt(candidate) or WAKE.match(candidate):return command
            # Both texts must be conversational; force explicit text-only question route.
            LOG.info('Live Whisper: low-confidence conversation refined')
            return 'вопрос: '+candidate
        except Exception:LOG.exception('Live ASR fallback');return command
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.refine', _ul2_error)
        raise

def chat_request(obj,original,messages,tools=None,timeout=180):
    try:
        import ultron_core as u,jarvis_ai as ai
        from jarvis_generation_cancel import GenerationCancelled,check_cancelled
        cfg=settings();question=messages[-1].get('content','') if messages else ''
        active=getattr(obj,'_live_active',None)
        if tools or not messages or not cfg['chat'] or not active or not active.is_set() or u.settings()['gaming'] or SPECIAL.search(question) or not ai.PLAIN_QUESTION.match(ai.normalize(question)):
            return original(messages,tools,timeout)
        session=getattr(u._TLS,'speech',None);model=cfg['model'];parts=[];done=False;start=time.monotonic()
        try:
            check_cancelled();new=[dict(m) for m in messages];new[0]['content']+='\nВеди естественный разговор по-русски. Учитывай предыдущие реплики. Отвечай как собеседник, обычно 1–3 коротких предложения, без списков и служебных тегов. Не утверждай, что выполнил действия на компьютере.'
            payload={'model':model,'messages':new,'stream':True,'keep_alive':cfg['keep_alive'],'options':{'num_ctx':3072,'num_predict':384,'temperature':.55},'think':False}
            try:obj.mark2.post(('model','LIVE • '+model))
            except Exception:pass
            for row in u.loopback('/api/chat',payload,obj.speech_cancel,timeout):
                msg=row.get('message') or {};content=msg.get('content','')
                if msg.get('tool_calls') or not isinstance(content,str):raise ValueError('Invalid dialogue response')
                if content:
                    if not parts:
                        from ultron_tools.latency import record
                        record('Qwen · первый текст',time.monotonic()-start)
                        LOG.info('LIVE first token %.2fs',time.monotonic()-start)
                    parts.append(content)
                    if session:session.feed(content)
                if row.get('done') is True:
                    if row.get('done_reason') not in ('stop',None,'length'):raise ValueError('Incomplete reply')
                    done=True
            answer=''.join(parts)
            if not done or not ai.clean_answer(answer):raise ValueError('Empty reply')
            from ultron_tools.latency import record
            record('Qwen · весь ответ',time.monotonic()-start)
            LOG.info('LIVE chat %.2fs',time.monotonic()-start)
            return {'role':'assistant','content':answer}
        except GenerationCancelled:raise
        except Exception:
            if obj.speech_cancel.is_set() or obj.closed.is_set():raise GenerationCancelled() from None
            LOG.exception('LIVE chat fallback')
            if session and session.sent:raise ai.AIError('Разговор прерван. Повтори вопрос.') from None
            if session:session.pending='';session.enabled=False
            return original(messages,tools,timeout)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.chat_request', _ul2_error)
        raise

def apply(j):
    try:
        import jarvis_ai as ai, mark2_core as m, ultron_audio as audio, ultron_core as u
        if getattr(m,'_voice_live_installed',False):return
        old_plain=ai.PLAIN_QUESTION;ai.PLAIN_QUESTION=re.compile('(?:'+old_plain.pattern+'|'+CHAT.pattern+')',re.I)
        old_request=m.selected_request
        # The original router runs FIRST. In active conversation only the unhandled
        # free-text fallback is made text-only; explicit AI/action/skill requests remain unchanged.
        old_submit=j.Jarvis.submit
        def submit(self,*args,**kwargs):
            previous=getattr(CTX,'obj',None);CTX.obj=self
            try:return old_submit(self,*args,**kwargs)
            finally:CTX.obj=previous
        j.Jarvis.submit=submit
        old_route_request=ai.route_request
        def route_request(assistant,text,catalog,resolver):
            reply,action=old_route_request(assistant,text,catalog,resolver)
            obj=getattr(CTX,'obj',None);active=getattr(obj,'_live_active',None)
            if not (active and active.is_set() and settings()['chat'] and not u.settings()['gaming'] and action and action[0]=='dialogue'):return reply,action
            source=action[1];raw=ai.normalize(text)
            if not isinstance(source,str) or not source.strip() or ACTION_INTENT.match(raw) or SPECIAL.search(raw) or ai.PLAIN_QUESTION.match(ai.normalize(source)):return reply,action
            return reply,('dialogue','вопрос: '+source)
        ai.route_request=route_request
        old_init=j.Jarvis.__init__
        def init(self,*a,**kw):
            old_init(self,*a,**kw)
            # Preload the CPU speech recognizer only, never the GPU conversation model.
            def warm():
                if settings()['whisper'] and not u.settings()['gaming'] and PYTHON.is_file() and (ROOT/'live_voice_models'/'whisper'/'model.bin').is_file():
                    worker_request({'op':'ping'},threading.Event(),self.closed,timeout=25)
            self.root.after(2200,lambda:threading.Thread(target=warm,daemon=True,name='Live ASR warmup').start() if not self.closed.is_set() else None)
        j.Jarvis.__init__=init
        def selected(obj,original,messages,tools=None,timeout=180):
            return chat_request(obj,lambda msgs,t=None,tm=180:old_request(obj,original,msgs,t,tm),messages,tools,timeout)
        m.selected_request=selected
        old_voice=audio.voice
        def voice():
            global _VOICE
            if settings()['voice']!='ruslan' or not VOICE.is_file():return old_voice()
            try:
                with _VOICE_LOCK:
                    if _VOICE is None:
                        from piper import PiperVoice
                        _VOICE=PiperVoice.load(VOICE,use_cuda=False)
                    return _VOICE
            except Exception:LOG.exception('Ruslan unavailable');return old_voice()
        audio.voice=voice
        old_route=ai.JarvisAI.route_local
        def route(self,raw):
            text=ai.normalize(raw)
            if text in ('режим живого общения','живой разговор','режим живого разговора'):
                return 'Режим живого общения активирован. Слушаю.',('dialogue_start',None)
            if text=='статус голосовых моделей':
                cfg=settings();return 'Живой диалог: '+cfg['model']+'. Whisper Small: '+('установлен' if (ROOT/'live_voice_models'/'whisper'/'model.bin').is_file() else 'не установлен')+'. Голос: '+cfg['voice']+'.',None
            return old_route(self,raw)
        ai.JarvisAI.route_local=route;m._voice_live_installed=True
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('voice_live.apply', _ul2_error)
        raise
