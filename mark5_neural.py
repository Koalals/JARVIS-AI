"""Local neural music providers and real project conversion. No model code runs in Jarvis' environment."""
from __future__ import annotations
import json, os, secrets, shutil, struct, subprocess, tempfile, time, urllib.request, urllib.parse, wave, uuid, threading
from pathlib import Path
from datetime import datetime
import ace_audio
ROOT=Path(__file__).resolve().parent
TOOLS=ROOT/'jarvis_neural_tools'
LIBRARY=ROOT/'jarvis_neural_beats'
ACE='http://127.0.0.1:8001'
LOCK=threading.Lock()
STEMS=('kick','snare','hihat','bass','chords','melody')

def check(cancel):
    try:
        if cancel is not None and cancel.is_set():raise ValueError('Операция отменена.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.check', _ul2_error)
        raise

def python_for(name):
    try:
        return TOOLS/name/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.python_for', _ul2_error)
        raise

def run(args,cancel=None,cwd=None,timeout=3600,log=None):
    try:
        check(cancel)
        log=Path(log) if log else TOOLS/'last_job.log';log.parent.mkdir(parents=True,exist_ok=True)
        with log.open('wb') as out:
            p=subprocess.Popen([str(x) for x in args],cwd=str(cwd) if cwd else None,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,shell=False,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            start=time.monotonic()
            try:
                while p.poll() is None:
                    check(cancel)
                    if time.monotonic()-start>timeout:raise ValueError('Превышено время выполнения.')
                    time.sleep(.25)
                if p.returncode:raise ValueError(f'Внешний модуль завершился с кодом {p.returncode}. Журнал: {log}')
            finally:
                if p.poll() is None:
                    p.terminate()
                    try:p.wait(5)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
        return log
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.run', _ul2_error)
        raise

def api(path,data=None,timeout=15):
    # No external URL, no proxy, no redirect to a third party.
    try:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**kw):return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        req=urllib.request.Request(ACE+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with opener.open(req,timeout=timeout) as response:return json.load(response)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.api', _ul2_error)
        raise

def ace_ready():
    try:
        try:
            result=unwrap(api('/health',timeout=2));return isinstance(result,dict) and result.get('status')=='ok'
        except (OSError,ValueError):return False
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.ace_ready', _ul2_error)
        raise

def unwrap(r):
    try:
        if not isinstance(r,dict) or r.get('code',200)!=200 or r.get('error'):raise ValueError('ACE-Step: '+str(r.get('error') if isinstance(r,dict) else r)[:300])
        return r.get('data',r)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.unwrap', _ul2_error)
        raise

def download_audio(url,dest,cancel):
    try:
        u=urllib.parse.urlsplit(url)
        if u.netloc and (u.hostname not in ('127.0.0.1','localhost') or u.port!=8001):raise ValueError('ACE-Step вернул не локальный адрес.')
        if u.path!='/v1/audio':raise ValueError('Неожиданный адрес аудиофайла ACE-Step.')
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**kw):return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        dest=Path(dest); partial=dest.with_name('.'+dest.name+'.download')
        with opener.open(ACE+u.path+('?' + u.query if u.query else ''),timeout=60) as resp, partial.open('wb') as f:
            count=0
            while True:
                check(cancel);data=resp.read(1024*1024)
                if not data:break
                count+=len(data)
                if count>512*1024*1024:raise ValueError('Аудиофайл превышает лимит 512 МБ.')
                f.write(data)
        if not count:raise ValueError('ACE-Step returned an empty audio file.')
        os.replace(partial,dest)
        normalize_audio(dest)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.download_audio', _ul2_error)
        raise

def duration(p):
    try:
        try:return ace_audio.duration(p)
        except (OSError,ValueError,struct.error) as e:raise ValueError('Некорректный WAV: '+str(p)+' — '+str(e)) from e
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.duration', _ul2_error)
        raise

def decode_audio(src,dst):
    # Use existing decoder only; never download an extra AI or dependency.
    try:
        script="""import soundfile as sf,sys
with sf.SoundFile(sys.argv[1]) as src:
    if len(src)<=0 or src.channels not in (1,2): raise ValueError('Invalid audio channels or frames')
    with sf.SoundFile(sys.argv[2],'w',samplerate=src.samplerate,channels=src.channels,format='WAV',subtype='PCM_16') as dst:
        for block in src.blocks(blocksize=65536,dtype='float32',always_2d=True): dst.write(block)
"""
        import ace_only
        choices=[]
        for name in ('python_embeded','python_embedded'):
            choices.append(ace_only.REPO/name/'python.exe')
        choices.append(ace_only.REPO/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python'))
        import sys
        choices.append(Path(sys.executable))
        for py in choices:
            if not py.is_file():continue
            try:
                run([py,'-c',script,src,dst],timeout=180,log=Path(src).parent/'audio_decode.log');return
            except (OSError,ValueError):pass
        ffmpeg=shutil.which('ffmpeg')
        if ffmpeg:
            run([ffmpeg,'-nostdin','-v','error','-y','-i',src,'-map','0:a:0','-c:a','pcm_s16le','-f','wav',dst],timeout=180,log=Path(src).parent/'audio_decode.log');return
        raise ValueError('Не удалось декодировать аудио. Исходный файл сохранён: '+str(src)+'. Журнал audio_decode.log (если создан).')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.decode_audio', _ul2_error)
        raise

def normalize_audio(p):
    try:
        try:return ace_audio.normalize(p,decode_audio)
        except (OSError,ValueError,struct.error) as e:raise ValueError('Не удалось привести WAV к PCM16: '+str(p)+' — '+str(e)) from e
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.normalize_audio', _ul2_error)
        raise

def write_meta(path,data):
    try:
        path=Path(path); tmp=path.with_name('.'+path.name+'.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.write_meta', _ul2_error)
        raise


def ace_generate(prompt,bpm,seconds,dest,cancel,seed=None):
    try:
        check(cancel)
        if not ace_ready():raise ValueError('ACE-Step не запущен. Запусти START_ACE.cmd из папки обновления или официальный start_api_server.bat.')
        seed=secrets.randbelow(2**31) if seed is None else int(seed)
        started=time.perf_counter()
        payload={'prompt':prompt+', instrumental beat, no vocals, no singing, no spoken words','lyrics':'[inst]','bpm':bpm,'audio_duration':seconds,'time_signature':'4','audio_format':'wav','batch_size':1,'inference_steps':8,'infer_method':'ode','thinking':False,'use_format':False,'use_cot_caption':False,'use_cot_language':False,'sample_mode':False,'use_random_seed':False,'seed':seed,'task_type':'text2music'}
        task=unwrap(api('/release_task',payload,60));tid=task.get('task_id') if isinstance(task,dict) else None
        if not tid:raise ValueError('ACE-Step не вернул task_id: '+str(task)[:250])
        request=Path(dest).parent/'request.json'
        meta={'seed':seed,'task_id':tid,'requested_bpm':bpm,'bpm':bpm,'prompt':prompt,'requested_seconds':seconds,'engine':'ACE-Step 1.5'}
        write_meta(request,meta)
        deadline=time.monotonic()+3600
        while time.monotonic()<deadline:
            check(cancel);rows=unwrap(api('/query_result',{'task_id_list':[tid]},30))
            if isinstance(rows,list) and rows:
                row=rows[0];status=int(row.get('status',0))
                if status==2:raise ValueError('ACE-Step: ошибка генерации. '+str(row.get('result',''))[:250])
                if status==1:
                    results=row.get('result');results=json.loads(results) if isinstance(results,str) else results
                    if not isinstance(results,list) or not results or not results[0].get('file'):raise ValueError('ACE-Step не вернул аудио.')
                    finished=time.perf_counter()
                    from ultron_tools.latency import record
                    record('ACE-Step · ожидание готового трека',finished-started)
                    meta.update(model_metadata=results[0].get('metas',{}),dit_model=results[0].get('dit_model',''),generation_info=results[0].get('generation_info',''),generation_seconds=round(finished-started,2))
                    write_meta(request,meta)
                    download_audio(results[0]['file'],dest,cancel)
                    record('ACE-Step · получение и обработка аудио',time.perf_counter()-finished)
                    meta['audio_processing_seconds']=round(time.perf_counter()-finished,2)
                    return meta
            interval=.5 if seconds<=30 else 1.0 if seconds<=120 else 2.0
            if cancel is not None:cancel.wait(interval)
            else:time.sleep(interval)
        raise ValueError('ACE-Step: тайм-аут. Проверь сервер.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.ace_generate', _ul2_error)
        raise

def demucs_split(folder,cancel):
    try:
        py=python_for('demucs_env')
        if not py.is_file():raise ValueError('Demucs не установлен. Открой Настройки музыки → Установить модели → пункт 3 (Demucs).')
        run([py,'-m','demucs','-n','htdemucs','-d','cpu','-o',folder/'separation',folder/'mix.wav'],cancel,log=folder/'demucs.log')
        src=folder/'separation'/'htdemucs'/'mix'
        for name in ('drums','bass','other','vocals'):duration(src/(name+'.wav'))
        for name in ('drums','bass','other','vocals'):shutil.copy2(src/(name+'.wav'),folder/(name+'.wav'))
        return [folder/(n+'.wav') for n in ('drums','bass','other','vocals')]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.demucs_split', _ul2_error)
        raise

def select_stems(folder):
    try:
        folder=Path(folder)
        separated=[folder/(n+'.wav') for n in ('drums','bass','other','vocals')]
        if all(p.is_file() for p in separated):return separated
        original=[folder/(n+'.wav') for n in STEMS]
        if all(p.is_file() for p in original):return original
        if (folder/'mix.wav').is_file():return [folder/'mix.wav']
        raise ValueError('В папке нет поддерживаемых WAV дорожек.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.select_stems', _ul2_error)
        raise

def rpp_write(folder,bpm,files,path):
    # REAPER interchange with explicit duration and per-track media, consumed by DawVert.
    try:
        bpm=int(bpm)
        if not 30<=bpm<=300:raise ValueError('BPM вне диапазона 30–300.')
        lines=['<REAPER_PROJECT 0.1 "7.0" 0','  TEMPO %d 4 4'%bpm]
        for file in files:
            file=Path(file).resolve(strict=True)
            if file.parent!=Path(folder).resolve() or '"' in str(file) or '\n' in str(file):raise ValueError('Некорректный путь WAV.')
            sec=duration(file);name=file.stem
            lines+=['  <TRACK {'+str(uuid.uuid4()).upper()+'}',f'    NAME "{name}"','    VOLPAN 0.8 0 -1 -1 1','    MAINSEND 1 0','    <ITEM','      POSITION 0',f'      LENGTH {sec:.9f}','      LOOP 0','      SOFFS 0','      PLAYRATE 1 1 0 -1 0 0.0025',f'      NAME "{name}"','      VOLPAN 1 0 1 -1','      <SOURCE WAVE',f'        FILE "{file.as_posix()}"','      >','    >','  >']
        lines+=['>'];Path(path).write_text('\n'.join(lines)+'\n',encoding='utf-8');return Path(path)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.rpp_write', _ul2_error)
        raise

def valid_flp(p):
    # Basic structure, NOT proof FL Studio can open/play the project.
    try:
        try:
            p=Path(p);n=p.stat().st_size
            with p.open('rb') as f:
                h=f.read(22)
            return n>30 and len(h)==22 and h[:4]==b'FLhd' and struct.unpack_from('<I',h,4)[0]==6 and h[14:18]==b'FLdt' and struct.unpack_from('<I',h,18)[0]==n-22
        except (OSError,struct.error):return False
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.valid_flp', _ul2_error)
        raise

def convert(folder,bpm,cancel=None,mode='audio'):
    try:
        folder=Path(folder).resolve(strict=True);check(cancel)
        if mode not in ('audio','midi'):raise ValueError('Unknown export mode')
        final=folder/('JARVIS_Notes.flp' if mode=='midi' else 'JARVIS_Track.flp')
        if final.exists():
            if not valid_flp(final):raise ValueError('Существующий FLP поврежден; не перезаписываю: '+str(final))
            return final
        if mode=='audio':
            files=select_stems(folder)
            for file in files:check(cancel);normalize_audio(file)
            source=rpp_write(folder,bpm,files,folder/'JARVIS_Track.rpp');it='reaper'
        else:
            source=folder/'beat.mid';it='midi'
            if not source.is_file() or source.read_bytes()[:4]!=b'MThd':raise ValueError('Нет корректного beat.mid.')
        repo=TOOLS/'DawVert';py=python_for('dawvert_env');script=repo/'dawvert_cmd.py'
        if not py.is_file() or not script.is_file():raise ValueError('DawVert не установлен. WAV/MIDI/RPP сохранены. Восстанови FLP-конвертер из прежнего пакета Neural Beat Studio.')
        partial=folder/('.jarvis-'+uuid.uuid4().hex+'.flp')
        try:
            run([py,script,'-it',it,'-i',source,'-ot','flp','-o',partial],cancel,cwd=repo,timeout=300,log=folder/('convert_'+mode+'.log'))
            if not valid_flp(partial):raise ValueError('DawVert не создал структурно корректный FLP. Проверь convert_'+mode+'.log.')
            if final.exists():raise ValueError('Проект уже существует; не перезаписываю.')
            partial.rename(final);return final
        finally:partial.unlink(missing_ok=True)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.convert', _ul2_error)
        raise

def open_project(p):
    try:
        import mark5_beats as beats
        if not valid_flp(p):raise ValueError('FLP не прошел проверку структуры.')
        exe=beats.fl_path()
        if not exe:raise ValueError('Укажи FL64.exe в настройках музыки. Проект сохранен: '+str(p))
        subprocess.Popen([str(exe),str(p)],cwd=str(exe.parent),shell=False)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.open_project', _ul2_error)
        raise

def export_report(folder,bpm,cancel=None,auto_open=False,mode='audio'):
    try:
        folder=Path(folder)
        try:
            p=convert(folder,bpm,cancel,mode)
            message='FLP создан (проверен заголовок; открытие в FL Studio не проверено): '+str(p)
            if auto_open:
                check(cancel);open_project(p);message+='\nЗапуск FL Studio запрошен.'
            return message
        except (OSError,ValueError) as e:return 'Проект FLP не завершен или не открыт: '+str(e)+'\nИсходные файлы: '+str(folder)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.export_report', _ul2_error)
        raise

def unique_folder(base,label):
    try:
        base.mkdir(parents=True,exist_ok=True)
        return base/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+label+'_'+uuid.uuid4().hex[:6])
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.unique_folder', _ul2_error)
        raise

def neural_track(prompt,bpm,seconds,split=True,auto_open=False,cancel=None):
    try:
        prompt=prompt.strip();bpm=int(bpm);seconds=int(seconds)
        if not 3<=len(prompt)<=1000 or not 30<=bpm<=300 or not 10<=seconds<=600:raise ValueError('Описание 3–1000 символов, BPM 30–300, длительность 10–600 секунд.')
        if not LOCK.acquire(blocking=False):raise ValueError('Музыкальный нейродвижок занят.')
        folder=None
        try:
            folder=unique_folder(LIBRARY,'ace');folder.mkdir()
            meta=ace_generate(prompt,bpm,seconds,folder/'mix.wav',cancel)
            meta.update(prompt=prompt,seconds=duration(folder/'mix.wav'),engine='ACE-Step 1.5',bpm=bpm)
            write_meta(folder/'neural.json',meta)
            warning=''
            if split:
                try:demucs_split(folder,cancel)
                except (OSError,ValueError) as e:warning='\nРазделение не завершено: '+str(e)+'; проект из одного WAV.'
            check(cancel)
            export_started=time.perf_counter()
            report=export_report(folder,bpm,cancel,auto_open)
            meta['flp_seconds']=round(time.perf_counter()-export_started,2)
            write_meta(folder/'neural.json',meta)
            return 'Нейротрек: '+str(folder)+warning+'\n'+report+'\nВремя: ИИ '+str(meta.get('generation_seconds','—'))+' с; скачивание/декодирование '+str(meta.get('audio_processing_seconds','—'))+' с; FLP '+str(meta['flp_seconds'])+' с.'
        finally:LOCK.release()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.neural_track', _ul2_error)
        raise

def recover_beat(folder,bpm=None,cancel=None,auto_open=False):
    try:
        folder=Path(folder).resolve(strict=True)
        if folder.parent!=LIBRARY.resolve() or not (folder/'mix.wav').is_file():raise ValueError('Выбери папку конкретного нейробита внутри jarvis_neural_beats с mix.wav.')
        if not LOCK.acquire(blocking=False):raise ValueError('Сначала дождись завершения текущего бита.')
        try:
            check(cancel)
            meta={}
            for name in ('neural.json','request.json'):
                try:
                    value=json.loads((folder/name).read_text(encoding='utf-8'))
                    if isinstance(value,dict):meta=value;break
                except (OSError,ValueError):pass
            bpm=int(bpm if bpm is not None else meta.get('bpm',meta.get('requested_bpm',0)))
            if not 30<=bpm<=300:raise ValueError('Укажи исходный BPM (30–300).')
            seconds=normalize_audio(folder/'mix.wav')
            meta.update(bpm=bpm,seconds=seconds,engine='ACE-Step 1.5',recovered=True)
            write_meta(folder/'neural.json',meta)
            check(cancel)
            return 'Бит восстановлен без повторной генерации: '+str(folder)+'\n'+export_report(folder,bpm,cancel,auto_open)
        finally:LOCK.release()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.recover_beat', _ul2_error)
        raise


def midi_melody(cfg,cancel=None):
    try:
        import mark5_beats as beats
        py=python_for('midi_env')
        if not py.is_file():raise ValueError('MIDI-GPT не установлен. Открой Настройки музыки → Установить модели.')
        if not LOCK.acquire(blocking=False):raise ValueError('Музыкальный нейродвижок занят.')
        try:
            with tempfile.TemporaryDirectory() as td:
                path=Path(td)/'notes.json'
                run([py,ROOT/'jarvis_midi_worker.py',path,cfg['bars'],cfg['seed']],cancel,log=TOOLS/'midi.log')
                notes=json.loads(path.read_text(encoding='utf-8'));end=cfg['bars']*1920
                # Retain AI timing, constrain pitches to the accompanying chord pitch classes.
                events=beats.arrange(cfg);out=[]
                for at,n,d,v in notes:
                    at,n,d,v=map(int,(at,n,d,v));bar=at//1920
                    if not 0<=at<end or d<=0 or not 0<=n<=127:continue
                    pcs={pitch%12 for t,pitch,ln,vel in events['chords'] if t//1920==bar}
                    n=60+n%12 if n<48 or n>84 else n
                    if pcs:n=min((i for i in range(48,85) if i%12 in pcs),key=lambda i:abs(i-n))
                    out.append((at,n,min(d,end-at),max(1,min(127,v))))
                if not out:raise ValueError('MIDI-GPT не создал пригодных нот.')
                events['melody']=sorted(out);dest=beats.generate_v2(cfg,cancel,events=events)
                (dest/'neural_melody.json').write_text(json.dumps({'model':'yellow_medium','note_count':len(out),'seed':cfg['seed'],'license':'Check checkpoint license before commercial use.'}),encoding='utf-8')
                return dest
        finally:LOCK.release()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.midi_melody', _ul2_error)
        raise

def status():
    try:
        return '\n'.join(['ACE-Step API: '+('доступен' if ace_ready() else 'не отвечает'), 'MIDI-GPT окружение: '+('найдено' if python_for('midi_env').is_file() else 'нет'), 'Demucs окружение: '+('найдено' if python_for('demucs_env').is_file() else 'нет'), 'FLP converter: '+('найден' if python_for('dawvert_env').is_file() and (TOOLS/'DawVert'/'dawvert_cmd.py').is_file() else 'нет'), 'Проверка моделей и FL Studio выполняется отдельно.'])
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_neural.status', _ul2_error)
        raise
