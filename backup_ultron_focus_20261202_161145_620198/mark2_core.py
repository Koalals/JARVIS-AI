"""MARK II adapter; the original Jarvis/Ultron commands remain authoritative."""
from __future__ import annotations
import logging, re, threading, time
import mark2_services as svc
LOG=logging.getLogger('mark2');CTX=threading.local()

def route(raw):
    from ultron_tools.integration import command as workshop_command
    tool=workshop_command(raw)
    if tool:return tool
    from jarvis_ai import normalize
    t=normalize(raw)
    t=re.sub(r'^(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,:.!?-]+','',t).strip()
    commands={
        'протокол гейминг':('gaming',True),'протокол gaming':('gaming',True),'протокол страж':('guardian',None),'протокол guardian':('guardian',None),
        'протокол гений':('mode','reason'),'протокол genius':('mode','reason'),'протокол феникс':('phoenix',None),'протокол phoenix':('phoenix',None),
        'протокол архитектор':('architect',None),'протокол architect':('architect',None),'протокол ночь':('night',None),'протокол night':('night',None),
        'отключи режим гения':('mode','auto'),'автоматический выбор модели':('mode','auto'),'режим программиста':('mode','code'),
        'что на экране':('vision','Опиши, что видно на экране.'),'проанализируй экран':('vision','Опиши содержимое экрана и видимые проблемы.'),
        'что это за ошибка на экране':('vision','Объясни видимую ошибку и предложи решение.'),'какие кнопки в окне':('inspect',None),'покажи кнопки окна':('inspect',None),
        'температура компьютера':('guardian',None),'диагностика mark ii':('phoenix',None),'диагностика марк два':('phoenix',None),
        'спящий режим':('sleep',None),'переведи компьютер в спящий режим':('sleep',None),
    }
    if t in commands:return commands[t]
    from ultron_arena_ui import voice_route as arena_voice_route
    extension=arena_voice_route(t)
    if extension:return extension
    from ultron_forge import voice_route as forge_voice_route
    extension=forge_voice_route(t)
    if extension:return extension
    from ultron_hub import route as ultron_route
    extension=ultron_route(t)
    if extension:return ('ultron_hub',extension)
    from mark5_services import route as mark5_route
    extension=mark5_route(t)
    if extension:return extension
    from mark4_services import route as mark4_route
    extension=mark4_route(t)
    if extension:return extension
    from mark3_data import route as mark3_route
    new_command=mark3_route(t)
    if new_command:return new_command
    m=re.fullmatch(r'(?:нажми кнопку|нажать кнопку)\s+(.{1,100})',t)
    if m:return 'click',m.group(1).strip('«»"')
    m=re.fullmatch(r'(?:посмотри на экран|анализ экрана)[: ]+(.{1,300})',t)
    if m:return 'vision',m.group(1)
    return None

def dispatch(obj,op,arg,confirm):
    from ultron_core import set_setting
    cancel=obj.speech_cancel
    if cancel.is_set() or obj.closed.is_set():return ''
    if op=='tool':
        from ultron_tools.integration import dispatch as workshop_dispatch
        return workshop_dispatch(arg,cancel)
    if op=='arena_open':
        obj.mark2.request_arena(arg)
        return 'Открываю аналитику ARENA.'
    if op=='forge_open':
        obj.mark2.request_forge(arg)
        return 'Открываю каталог FORGE.'
    if op=='ultron_hub':
        from ultron_hub import dispatch as ultron_dispatch
        return ultron_dispatch(arg,cancel)
    if op=='mark5':
        from mark5_services import dispatch as mark5_dispatch
        return mark5_dispatch(arg,cancel)
    if op=='mark4':
        from mark4_services import dispatch as mark4_dispatch
        return mark4_dispatch(arg,cancel)
    if op in ('mark3_tasks','mark3_add','mark3_notes'):
        from mark3_data import dispatch as mark3_dispatch
        return mark3_dispatch(op,arg)
    if op=='gaming':set_setting('gaming',True);return 'GAMING: игровой режим Ultron включён. Для отключения скажи «выключи игровой режим».'
    if op=='guardian':svc.save(guardian=True);return 'GUARDIAN: '+svc.guardian_report()+'. Предупреждения о температуре включены; это не антивирус.'
    if op=='mode':svc.save(mode=arg);return 'GENIUS: режим '+arg+'. Неустановленная модель заменяется основной Qwen.'
    if op=='phoenix':return svc.diagnose()
    if op=='architect':return svc.architect(cancel,confirm)
    if op=='night':
        file=svc.night_backup();return 'NIGHT: настройки сохранены в '+file.name+'. Скажи «спящий режим» для перехода в сон после подтверждения.'
    if op=='sleep':
        if not confirm('Перевести компьютер в спящий режим? Сохрани открытые документы.', 'NIGHT') or cancel.is_set():return 'Отменено.'
        import os,ctypes
        if os.name!='nt':return 'Сон доступен только на Windows.'
        # Allow Windows to decide whether sleep is supported; do not force critical mode.
        fn=ctypes.windll.powrprof.SetSuspendState;fn.argtypes=[ctypes.c_ubyte]*3;fn.restype=ctypes.c_ubyte
        return 'Возврат из спящего режима.' if fn(0,0,0) else 'Windows не разрешила переход в сон.'
    if op=='vision':
        try:return svc.vision(arg,cancel)
        except Exception as e:
            if cancel.is_set():return ''
            LOG.warning('Vision unavailable: %s',type(e).__name__);return 'Зрение недоступно. Проверь модель VISION, Pillow и Ollama.'
    if op in ('inspect','click'):
        try:
            import pythoncom
            pythoncom.CoInitialize()
            try:return svc.inspect_window() if op=='inspect' else svc.click_exact(arg,confirm,cancel)
            finally:pythoncom.CoUninitialize()
        except Exception as e:
            LOG.warning('UIA unavailable: %s',type(e).__name__);return 'UI Automation недоступна для этого окна. Ничего дополнительно не нажимаю.'
    return 'Неизвестный протокол MARK II.'

def selected_request(obj,original,messages,tools=None,timeout=180):
    """Use specialized models only for text-only questions; tools always use existing Qwen."""
    import ultron_core as u, jarvis_ai as ai
    from jarvis_generation_cancel import GenerationCancelled,check_cancelled
    if tools or not messages or u.settings()['gaming']:
        obj.mark2.post(('model','BASE • '+ai.MODEL));return original(messages,tools,timeout)
    question=messages[-1].get('content','');cfg=svc.config()
    # Explicit memory recall remains on Ultron's semantic path.
    if re.search(r'\b(?:помнишь|вспомни|раньше|прошл[а-я]+ разговор|говорил[аи]? тебе)\b',question,re.I):return original(messages,tools,timeout)
    mode,model=svc.select_model(question,cfg,obj.mark2.models,ai.MODEL)
    obj.mark2.post(('model',mode.upper()+' • '+model))
    if model==ai.MODEL and not (mode=='reason' and cfg['reason']==model and model in obj.mark2.models):return original(messages,tools,timeout)
    check_cancelled();session=getattr(u._TLS,'speech',None);parts=[];done=False;start=time.monotonic()
    payload={'model':model,'messages':messages,'stream':True,'keep_alive':'2m','options':{'num_ctx':4096,'num_predict':1024 if mode in ('code','reason') else 384,'temperature':.2}}
    if re.search(r'qwen3(?:[.:/-]|$)',model,re.I):payload['think']=mode=='reason'
    try:
        for row in u.loopback('/api/chat',payload,obj.speech_cancel,timeout):
            msg=row.get('message') or {};content=msg.get('content','')
            if not isinstance(content,str) or msg.get('tool_calls'):raise ValueError('Unexpected tool call')
            if content:
                if not parts:LOG.info('MARK II first token %.3fs mode=%s',time.monotonic()-start,mode)
                parts.append(content)
                if session and mode!='code':session.feed(content)
            if row.get('done') is True:
                if row.get('done_reason') not in ('stop',None):raise ValueError('Incomplete response')
                done=True
        answer=''.join(parts)
        if not done or not ai.clean_answer(answer):raise ValueError('Empty answer')
        return {'role':'assistant','content':answer}
    except GenerationCancelled:raise
    except Exception:
        LOG.warning('Specialized model unavailable; mode=%s',mode)
        if not session or not session.sent:
            if session:session.pending='';session.enabled=False
            obj.mark2.post(('model','BASE • '+ai.MODEL));return original(messages,tools,timeout)
        raise ai.AIError('Ответ прерван. Повтори вопрос.') from None

def apply(j):
    import jarvis_ai as ai, jarvis_yandex_music as music, jarvis_action_status as status
    from ultron_arena_ui import Dashboard  # ULTRON platform
    cls=j.Jarvis
    if getattr(cls,'_mark2_installed',False):return
    old_init=cls.__init__;old_execute=cls.execute;old_message=cls.add_message;old_close=cls.close;old_route=ai.JarvisAI.route_local;old_local=ai.JarvisAI.local;old_music=music.route;old_final=status.final_reply
    def init(self,*a,**kw):
        old_init(self,*a,**kw);self.mark2=Dashboard(self)
        if self.last_reply:self.mark2.record('JARVIS',self.last_reply)
        request=self.dialogue.request
        self.dialogue.request=lambda messages,tools=None,timeout=180:selected_request(self,request,messages,tools,timeout)
    def message(self,name,text):
        result=old_message(self,name,text)
        if hasattr(self,'mark2'):self.mark2.record(name,text)
        return result
    def execute(self,reply,action,sound,device_id=None):
        CTX.obj=self
        try:return old_execute(self,reply,action,sound,device_id)
        finally:CTX.obj=None
    def local(self,command,prepare,confirm,perform):
        if command[0]=='mark2':
            obj=getattr(CTX,'obj',None)
            return dispatch(obj,*command[1],confirm) if obj else 'MARK II: нет активного сеанса.'
        return old_local(self,command,prepare,confirm,perform)
    def mkroute(raw):
        result=route(raw)
        return ('',('ai_local',('mark2',result))) if result else None
    def music_route(raw):return mkroute(raw) or old_music(raw)
    def ai_route(self,raw):return mkroute(raw) or old_route(self,raw)
    def close(self):
        if hasattr(self,'mark2'):self.mark2.close()
        return old_close(self)
    def final(action,reply,failed=False):
        # Screen text and UI labels may be private. Don't add them to the application log.
        if action and action[0]=='ai_local' and action[1][0]=='mark2' and action[1][1][0] in ('vision','inspect','click'):
            return 'Не получается.' if failed else reply
        return old_final(action,reply,failed)
    old_submit=cls.submit
    def submit(self,text=None):
        from command_router import is_interrupt
        if text and is_interrupt(text) and hasattr(self,'mark2'):
            self.mark2.mark4_cancel.set()
            self.mark2.hub_cancel.set()
            self.mark2.forge_cancel.set()
            self.mark2.arena_cancel.set()
        return old_submit(self,text)
    cls.submit=submit
    cls.__init__=init;cls.execute=execute;cls.add_message=message;cls.close=close;cls._mark2_installed=True;ai.JarvisAI.route_local=ai_route;ai.JarvisAI.local=local;music.route=music_route;status.final_reply=final
    # Requests explicitly framed as text-only programming/reasoning questions.
    old_concise=ai.concise_answer
    def concise(value,question):
        if re.match(r'^(?:напиши (?:пример )?код|объясни код|вопрос.*(?:python|javascript|rust|sql))\b',ai.normalize(question)):
            return ai.clean_answer(value)[:2000]
        return old_concise(value,question)
    ai.concise_answer=concise
    ai.PLAIN_QUESTION=re.compile('(?:'+ai.PLAIN_QUESTION.pattern+r'|^(?:напиши (?:пример )?код\b|объясни код\b|реши задачу\b|сравни\b|докажи\b|проанализируй\b))',re.I)
