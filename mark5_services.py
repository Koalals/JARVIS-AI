"""MARK V local-only extension. No arbitrary commands, no automatic deletion."""
from __future__ import annotations
import os, re, time, sqlite3, json, hashlib, difflib, zipfile, tempfile, shutil
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter
from contextlib import closing
import mark4_services as m
import mark3_data as d
import mark5_beats as beats
import mark5_neural as neural

def paused():
    try:
        with m.connect() as c:return [dict(r) for r in c.execute('SELECT * FROM alarms WHERE active=2 ORDER BY due,id')]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.paused', _ul2_error)
        raise

def pause_timer(i,now=None):
    try:
        now=time.time() if now is None else now
        with m.connect() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM alarms WHERE id=? AND active=1',(int(i),)).fetchone()
            if not r:raise ValueError('Таймер уже остановлен или не найден.')
            if r['period']:raise ValueError('Пауза только для разовых таймеров, чтобы не менять расписание повтора.')
            if r['due']<=now:raise ValueError('Таймер уже истёк.')
            c.execute('UPDATE alarms SET active=2,due=? WHERE id=?',(max(1,r['due']-now),int(i)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.pause_timer', _ul2_error)
        raise

def resume_timer(i,now=None):
    try:
        with m.connect() as c:
            c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT due FROM alarms WHERE active=2 AND id=?',(int(i),)).fetchone()
            if not r:raise ValueError('Таймер не на паузе.')
            c.execute('UPDATE alarms SET active=1,due=? WHERE id=?',((time.time() if now is None else now)+r[0],int(i)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.resume_timer', _ul2_error)
        raise

def cancel_timer(i):
    try:
        with m.connect() as c:return bool(c.execute('UPDATE alarms SET active=0 WHERE id=? AND active IN (1,2)',(int(i),)).rowcount)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.cancel_timer', _ul2_error)
        raise

def ack_all():
    try:
        with m.connect() as c:return c.execute('UPDATE notices SET ack=1 WHERE ack=0').rowcount
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.ack_all', _ul2_error)
        raise

def remaining(s):
    try:
        s=max(0,int(s));return f'{s//3600:02d}:{s//60%60:02d}:{s%60:02d}'
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.remaining', _ul2_error)
        raise

def edit_task(i,title,due):
    try:
        title=title.strip();due=datetime.fromisoformat(due).replace(second=0,microsecond=0)
        if due.tzinfo is not None or not title or len(title)>240:raise ValueError('Название до 240 символов и местная дата/время.')
        with d.connect() as c:
            if not c.execute('UPDATE tasks SET title=?,due=? WHERE id=?',(title,due.isoformat(timespec='minutes'),int(i))).rowcount:raise ValueError('Задача не найдена.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.edit_task', _ul2_error)
        raise

def edit_note(i,title,body):
    try:
        title=title.strip();body=body.strip()
        if not title or not body or len(title)>160 or len(body)>20000:raise ValueError('Название до 160, текст до 20 000 символов.')
        with d.connect() as c:
            if not c.execute('UPDATE notes SET title=?,body=? WHERE id=?',(title,body,int(i))).rowcount:raise ValueError('Заметка не найдена.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.edit_note', _ul2_error)
        raise

def edit_snippet(i,title,body):
    try:
        title=m.clean(title,100);body=m.clean(body,12000)
        with m.connect() as c:
            if not c.execute('UPDATE snippets SET title=?,body=? WHERE id=?',(title,body,int(i))).rowcount:raise ValueError('Фрагмент не найден.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.edit_snippet', _ul2_error)
        raise

def export_ai(text):
    try:
        text=m.clean(text,50000);p=m.export_path('_ai.txt');p.write_text(text,encoding='utf-8');return p
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.export_ai', _ul2_error)
        raise

def verify_backup(path):
    """Verify own two-database backup without extraction into the project."""
    try:
        with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as td:
            names={m.DB.name,d.DB.name}
            if len(z.infolist())!=len(names) or set(z.namelist())!=names:raise ValueError('Ожидался архив двух локальных БД MARK III/IV.')
            if sum(i.file_size for i in z.infolist())>100*1024**2:raise ValueError('Архив слишком велик для проверки.')
            for name in sorted(names):
                target=Path(td)/name
                with z.open(name) as a,target.open('wb') as b:shutil.copyfileobj(a,b)
                with closing(sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)) as c:
                    if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError(name+': ошибки SQLite.')
            return 'PASS: ZIP и обе SQLite базы прошли проверку целостности. Восстановление не выполнялось.'
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.verify_backup', _ul2_error)
        raise

def system_extended():
    try:
        import psutil
        load=psutil.cpu_percent(interval=.15);uptime=max(0,time.time()-psutil.boot_time());v=psutil.virtual_memory()
        return f'CPU: {load:.0f}% | логических ядер: {psutil.cpu_count()}\nRAM: {v.available/2**30:.1f} ГиБ доступно из {v.total/2**30:.1f}\nАптайм: {int(uptime//86400)} дн. {remaining(uptime%86400)}\n'+m.system_report('disk')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.system_extended', _ul2_error)
        raise

def selected_path(path,base=None):
    try:
        base=Path(base or m.scope()).resolve();p=Path(path)
        if p.is_symlink():raise ValueError('Символическая ссылка запрещена.')
        p=p.resolve(strict=True)
        if not p.is_relative_to(base) or not p.is_file() or not m.is_safe_path(p.relative_to(base)):raise ValueError('Файл должен быть обычным и внутри выбранной рабочей папки.')
        return p
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.selected_path', _ul2_error)
        raise

def walk_files(cancel=None,seconds=12):
    try:
        base=m.scope();deadline=time.monotonic()+seconds;checked=0
        for folder,dirs,files in os.walk(base,followlinks=False):
            dirs[:]=[x for x in dirs if m.is_safe_path(Path(x)) and not (Path(folder)/x).is_symlink() and (Path(folder)/x).resolve().is_relative_to(base)]
            for n in files:
                if checked>=3500 or time.monotonic()>deadline or (cancel and cancel.is_set()):return
                checked+=1
                try:
                    p=selected_path(Path(folder)/n,base);yield base,p,p.stat().st_size
                except (OSError,ValueError):continue
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.walk_files', _ul2_error)
        raise

def file_filter(ext,query='',cancel=None):
    try:
        ext=ext.lower().strip().lstrip('.')
        if not re.fullmatch(r'[a-z0-9]{1,12}',ext):raise ValueError('Укажи одно расширение, например dwg.')
        query=query.casefold().strip();rows=[];checked=0
        for base,p,size in walk_files(cancel):
            checked+=1
            if p.suffix.lower()=='.'+ext and query in p.name.casefold():rows.append(str(p.relative_to(base)))
            if len(rows)>=100:break
        return f'Просмотрено: {checked}; найдено: {len(rows)} (поиск ограничен 3500 файлами / 12 с).\n'+'\n'.join(sorted(rows,key=str.casefold))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.file_filter', _ul2_error)
        raise

def digest_file(path,cancel=None,limit=256*1024**2,base=None,deadline=None):
    try:
        p=selected_path(path,base);h=hashlib.sha256();read=0;before=p.stat()
        if before.st_size>limit:raise ValueError('Файл превышает лимит хеширования.')
        with p.open('rb') as f:
            while True:
                if (cancel and cancel.is_set()) or (deadline is not None and time.monotonic()>deadline):raise ValueError('Остановлено.')
                b=f.read(1024**2)
                if not b:break
                read+=len(b)
                if read>limit:raise ValueError('Файл превышает лимит хеширования.')
                h.update(b)
        after=p.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Файл изменился в процессе проверки.')
        return h.hexdigest()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.digest_file', _ul2_error)
        raise

def duplicates(cancel=None):
    try:
        groups=defaultdict(list);deadline=time.monotonic()+18;total=0;out=[]
        for base,p,size in walk_files(cancel):
            if 0<size<=64*1024**2:groups[size].append((base,p))
        for size,files in groups.items():
            if len(files)<2:continue
            hits=defaultdict(list)
            for base,p in files:
                if total+size>256*1024**2 or time.monotonic()>deadline or (cancel and cancel.is_set()):break
                total+=size
                try:hits[digest_file(p,cancel,64*1024**2,base,deadline)].append(str(p.relative_to(base)))
                except (ValueError,OSError):continue
            for paths in hits.values():
                if len(paths)>1:out.append(f'{size:,} bytes each:\n  '+'\n  '.join(paths))
            if total>=256*1024**2 or time.monotonic()>deadline or (cancel and cancel.is_set()):break
        return 'Дубликаты по размеру + SHA-256. Ничего не удалено. Ограниченный просмотр: 3500 файлов, 18 с, 256 МиБ хеширования.\n\n'+('\n\n'.join(out[:40]) or 'В просмотренной части совпадений нет.')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.duplicates', _ul2_error)
        raise

def inventory(cancel=None):
    try:
        counts=Counter();sizes=Counter()
        for base,p,size in walk_files(cancel):
            ext=p.suffix.lower() or '(без расширения)';counts[ext]+=1;sizes[ext]+=size
        return f'Инвентаризация: {sum(counts.values())} файлов / {sum(sizes.values())/2**20:.1f} МиБ (ограниченная выборка)\n'+'\n'.join(f'{ext}: {counts[ext]} файлов • {size/2**20:.2f} МиБ' for ext,size in sizes.most_common(30))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.inventory', _ul2_error)
        raise

def json_format(text):
    try:
        text=m.clean(text,24000)
        def reject(s):raise ValueError('Недопустимое значение JSON: '+s)
        def pairs(xs):
            result={}
            for k,v in xs:
                if k in result:raise ValueError('Повторяющийся ключ JSON: '+k)
                result[k]=v
            return result
        return json.dumps(json.loads(text,parse_constant=reject,object_pairs_hook=pairs),ensure_ascii=False,indent=2,allow_nan=False)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.json_format', _ul2_error)
        raise

def text_diff(a,b):
    try:
        a=m.clean(a,24000);b=m.clean(b,24000)
        return '\n'.join(difflib.unified_diff(a.splitlines(),b.splitlines(),fromfile='before',tofile='after',lineterm='')) or 'Различий нет.'
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.text_diff', _ul2_error)
        raise

def journal_add(text):
    try:
        text=m.clean(text,4000)
        with m.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS project_journal(id INTEGER PRIMARY KEY, created TEXT NOT NULL, text TEXT NOT NULL)')
            return c.execute('INSERT INTO project_journal(created,text) VALUES(?,?)',(datetime.now().isoformat(timespec='minutes'),text)).lastrowid
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.journal_add', _ul2_error)
        raise

def journal_list():
    try:
        with m.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS project_journal(id INTEGER PRIMARY KEY, created TEXT NOT NULL, text TEXT NOT NULL)')
            return '\n\n'.join(f'{r["created"]} | №{r["id"]}\n{r["text"]}' for r in c.execute('SELECT * FROM project_journal ORDER BY id DESC LIMIT 50')) or 'Журнал пуст.'
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.journal_list', _ul2_error)
        raise

def plan_preview(text):
    try:
        from jarvis_ai import normalize
        from mark2_core import route
        lines=[x.strip() for x in m.clean(text,3000).splitlines() if x.strip()]
        if len(lines)>12:raise ValueError('До 12 команд на один план.')
        result=[]
        for i,line in enumerate(lines,1):
            # Only check recognition; do not dispatch or ask the LLM.
            try:r=route(normalize(line))
            except (ValueError,TypeError):r=None
            result.append(f'{i}. {line} — '+('распознана локальным маршрутизатором' if r else 'требует ручной проверки / исходного движка'))
        return 'ПРЕДПРОСМОТР. Ничего не выполнено.\n'+'\n'.join(result)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.plan_preview', _ul2_error)
        raise

def route(t):
    try:
        if t=='музыкальные модели':return 'mark5',('neural_status',None)
        if re.match(r'^(?:создай|напиши|сделай) midi бит(?: |$)',t):
            try:cfg=beats.voice_recipe(t.replace(' midi бит',' бит',1))
            except ValueError as e:return 'mark5',('error',str(e))
            if cfg:return 'mark5',('neural_midi',cfg)
        x=re.fullmatch(r'(?:создай|напиши|сделай) нейробит (.{3,700})',t)
        if x:
            prompt=x[1];bpm=re.search(r'(\d{2,3})\s*(?:bpm|бпм)',prompt);secs=re.search(r'(\d{2,3})\s*(?:секунд|сек)',prompt)
            return 'mark5',('neural_track',(prompt,int(bpm[1]) if bpm else 140,int(secs[1]) if secs else 60))
        exact={'протокол музыка':('beat',None),'бит студия':('beat',None),'библиотека битов':('beats',None),'открой fl studio':('fl',None),'найди дубликаты':('duplicates',None),'инвентаризация папки':('inventory',None),'журнал проекта':('journal',None),'расширенная диагностика':('system',None),'прочитай все уведомления':('ackall',None),'все таймеры':('timers',None)}
        if t in exact:return 'mark5',exact[t]
        for pattern,op in [(r'пауза таймера (\d+)','pause'),(r'продолжи таймер (\d+)','resume'),(r'отмени таймер (\d+)','cancel')]:
            x=re.fullmatch(pattern,t)
            if x:return 'mark5',(op,int(x[1]))
        x=re.fullmatch(r'запиши в журнал (.{1,4000})',t)
        if x:return 'mark5',('journaladd',x[1])
        x=re.fullmatch(r'найди файлы (?:с расширением )?\.?([a-z0-9]{1,12})',t)
        if x:return 'mark5',('ext',x[1])
        try:cfg=beats.voice_recipe(t)
        except ValueError as e:return 'mark5',('error',str(e))
        if cfg:return 'mark5',('beat',cfg)
        return None
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.route', _ul2_error)
        raise

def dispatch(arg,cancel):
    try:
        op,value=arg
        try:
            if cancel.is_set():return 'Отменено.'
            if op=='neural_status':
                import ace_only
                return ace_only.status()
            if op in ('neural_midi','beat'):
                from music_unified import create,MODES
                cfg=value or beats.recipe();length={4:'4 такта',8:'8 тактов',16:'16 тактов'}.get(int(cfg['bars']),'30 секунд')
                return create(MODES[0],cfg['genre'],cfg['bpm'],cfg['key'],length,mood=cfg['mood'],auto_open=m.get_setting('neural_open','0')=='1',cancel=cancel)
            if op=='neural_track':
                from music_unified import create_prompt
                return create_prompt(*value,auto_open=m.get_setting('neural_open','0')=='1',cancel=cancel)
            if op=='beats':
                from music_unified import list_music
                return '\n'.join(x['folder'].name+' • '+x['engine'] for x in list_music()[:15]) or 'Библиотека пока пуста.'
            if op=='fl':return beats.launch_fl()
            if op=='duplicates':return duplicates(cancel)
            if op=='inventory':return inventory(cancel)
            if op=='journal':return journal_list()
            if op=='journaladd':return 'Запись №'+str(journal_add(value))+' добавлена.'
            if op=='system':return system_extended()
            if op=='ackall':return 'Отмечено прочитанными: '+str(ack_all())
            if op=='timers':return '\n'.join(f'№{a["id"]}: {a["title"]} • '+remaining(a['due']-time.time()) for a in m.alarms())+'\n'+'\n'.join(f'№{a["id"]}: {a["title"]} • пауза '+remaining(a['due']) for a in paused())
            if op=='pause':pause_timer(value);return 'Таймер на паузе.'
            if op=='resume':resume_timer(value);return 'Таймер продолжен.'
            if op=='cancel':return 'Таймер отменён.' if cancel_timer(value) else 'Таймер не найден.'
            if op=='ext':return file_filter(value,cancel=cancel)
            if op=='error':return value
        except (ValueError,OSError,sqlite3.Error,ImportError) as e:return 'MARK V: '+str(e)
        return 'Команда MARK V не распознана.'
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark5_services.dispatch', _ul2_error)
        raise
