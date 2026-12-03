"""ULTRON local workspace. User-approved data only; no shell, arbitrary commands or network actions."""
from __future__ import annotations
from contextlib import contextmanager, closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3, json, re, hashlib, zipfile, time, os, math, collections, shutil, tempfile
ROOT=Path(__file__).resolve().parent
DB=ROOT/'ultron_hub.sqlite3'; EXPORT=ROOT/'ultron_exports'
SECRET=re.compile(r'(?i)\b(?:hf_[a-z0-9]{16,}|sk-[a-z0-9_-]{12,}|(?:api[_ -]?key|password|пароль|токен|secret)\s*[:=]\s*\S+)|-----BEGIN [A-Z ]*PRIVATE KEY-----')
SCHEMA='''CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,title TEXT NOT NULL,goal TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS steps(id INTEGER PRIMARY KEY,project INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,title TEXT NOT NULL,done INTEGER DEFAULT 0,priority INTEGER DEFAULT 2);
CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY,project INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,label TEXT NOT NULL,path TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS habits(id INTEGER PRIMARY KEY,title TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS habit_days(habit INTEGER REFERENCES habits(id) ON DELETE CASCADE,day TEXT NOT NULL,PRIMARY KEY(habit,day));
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY,project INTEGER,title TEXT NOT NULL,start REAL NOT NULL,finish REAL);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY,title TEXT NOT NULL,body TEXT NOT NULL,sha TEXT NOT NULL UNIQUE,source TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS presets(id INTEGER PRIMARY KEY,title TEXT NOT NULL UNIQUE,recipe TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS beat_meta(folder TEXT PRIMARY KEY,title TEXT NOT NULL DEFAULT '',rating INTEGER NOT NULL DEFAULT 0,tags TEXT NOT NULL DEFAULT '',favorite INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS missions(id INTEGER PRIMARY KEY,title TEXT NOT NULL,steps TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mission_runs(id INTEGER PRIMARY KEY,mission INTEGER,title TEXT NOT NULL,at TEXT NOT NULL,result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY,value TEXT NOT NULL);'''
@contextmanager
def connect():
    with closing(sqlite3.connect(DB,timeout=8)) as c:
        c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.executescript(SCHEMA)
        with c:yield c

def clean(x,n=240):
    x=str(x).strip()
    if not x or len(x)>n or SECRET.search(x):raise ValueError('Пустое/слишком длинное значение или возможный секрет.')
    return x

def now():return datetime.now().isoformat(timespec='seconds')
def rows(sql,args=()):
    with connect() as c:return [dict(r) for r in c.execute(sql,args)]
def write(sql,args=()):
    with connect() as c:return c.execute(sql,args).lastrowid

def get(k,default=''):
    r=rows('SELECT value FROM prefs WHERE key=?',(k,));return r[0]['value'] if r else default

def set_pref(k,v):write('INSERT INTO prefs VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(str(k),str(v)))

def project(title,goal=''):
    return write('INSERT INTO projects(title,goal,created) VALUES(?,?,?)',(clean(title),clean(goal,6000) if goal.strip() else '',now()))
def projects():return rows('SELECT p.*, (SELECT count(*) FROM steps s WHERE s.project=p.id) total,(SELECT count(*) FROM steps s WHERE s.project=p.id AND s.done=1) completed FROM projects p ORDER BY id DESC')
def edit_project(i,title,goal=''):write('UPDATE projects SET title=?,goal=? WHERE id=?',(clean(title),clean(goal,6000) if goal.strip() else '',int(i)))
def step(i,title,priority=2):
    if int(priority) not in (1,2,3):raise ValueError('Приоритет 1–3')
    return write('INSERT INTO steps(project,title,priority) VALUES(?,?,?)',(int(i),clean(title),int(priority)))
def steps(i):return rows('SELECT * FROM steps WHERE project=? ORDER BY done,priority,id',(int(i),))
def toggle_step(i):write('UPDATE steps SET done=1-done WHERE id=?',(int(i),))
def link(i,path,label=''):
    p=Path(path).expanduser().resolve(strict=True)
    if not (p.is_dir() or p.is_file()):raise ValueError('Выбери файл или папку')
    return write('INSERT INTO links(project,label,path) VALUES(?,?,?)',(int(i),clean(label or p.name),str(p)))
def links(i):return rows('SELECT * FROM links WHERE project=? ORDER BY id',(int(i),))
def habit(title):return write('INSERT INTO habits(title) VALUES(?)',(clean(title),))
def habits():
    today=date.today();out=rows('SELECT * FROM habits ORDER BY id')
    for r in out:
        days={x['day'] for x in rows('SELECT day FROM habit_days WHERE habit=?',(r['id'],))};n=0;t=today if today.isoformat() in days else today-timedelta(days=1)
        while t.isoformat() in days:n+=1;t-=timedelta(days=1)
        r.update(done=today.isoformat() in days,streak=n,week=sum((today-timedelta(days=j)).isoformat() in days for j in range(7)))
    return out

def mark_habit(i,day=None):
    day=day or date.today().isoformat();date.fromisoformat(day)
    with connect() as c:
        if c.execute('DELETE FROM habit_days WHERE habit=? AND day=?',(int(i),day)).rowcount==0:c.execute('INSERT INTO habit_days VALUES(?,?)',(int(i),day))
def session_start(title,project_id=None):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM sessions WHERE finish IS NULL').fetchone():raise ValueError('Сначала заверши активную сессию.')
        return c.execute('INSERT INTO sessions(project,title,start) VALUES(?,?,?)',(project_id,clean(title),time.time())).lastrowid

def session_stop():
    with connect() as c:return c.execute('UPDATE sessions SET finish=? WHERE finish IS NULL',(time.time(),)).rowcount

def sessions():return rows('SELECT * FROM sessions ORDER BY id DESC LIMIT 200')
def session_seconds(r):return max(0,int((r['finish'] if r['finish'] is not None else time.time())-r['start']))
def doc_import(path):
    p=Path(path).resolve(strict=True)
    if p.suffix.lower() not in {'.txt','.md','.csv','.json','.log','.py','.js','.ts','.html','.yaml','.yml','.ini','.sql','.rs','.cpp'} or not p.is_file() or p.stat().st_size>1024*1024:raise ValueError('Текстовый файл до 1 МБ; PDF/DOCX не поддерживаются.')
    raw=p.read_bytes();body=raw.decode('utf-8-sig',errors='strict');clean(body,1_048_576)
    if '\x00' in body:raise ValueError('Двоичные данные')
    h=hashlib.sha256(raw).hexdigest()
    with connect() as c:
        c.execute('INSERT OR IGNORE INTO docs(title,body,sha,source,created) VALUES(?,?,?,?,?)',(clean(p.name),body,h,str(p),now()));return c.execute('SELECT id FROM docs WHERE sha=?',(h,)).fetchone()[0]

def documents():return rows('SELECT id,title,source,created,length(body) AS size FROM docs ORDER BY id DESC')
def document(i):
    r=rows('SELECT * FROM docs WHERE id=?',(int(i),));return r[0] if r else None

def search(q,limit=35):
    terms=re.findall(r'\w+',clean(q,160).casefold());out=[]
    if not terms:raise ValueError('Укажи слова для поиска')
    for r in rows('SELECT id,title,body FROM docs ORDER BY id DESC LIMIT 250'):
        txt=(r['title']+' '+r['body']).casefold();score=sum(txt.count(t) for t in terms)
        if all(t in txt for t in terms):
            idx=max(0,r['body'].casefold().find(terms[0])-80);out.append((score,r['id'],r['title'],r['body'][idx:idx+420]))
    return sorted(out,reverse=True)[:limit]

def preset_save(title,recipe):
    # Only whitelisted music configuration fields; no executable data.
    required={'genre','bpm','length','mood','prompt','key'}
    if set(recipe)!=required or not 30<=int(recipe['bpm'])<=300:raise ValueError('Некорректный пресет')
    for k,v in recipe.items():
        if k!='prompt' or v:clean(v,1000)
    write('INSERT INTO presets(title,recipe) VALUES(?,?) ON CONFLICT(title) DO UPDATE SET recipe=excluded.recipe',(clean(title),json.dumps(recipe,ensure_ascii=False)))
def presets():return rows('SELECT * FROM presets ORDER BY title')
def beat_meta(folder):
    r=rows('SELECT * FROM beat_meta WHERE folder=?',(str(Path(folder).resolve()),));return r[0] if r else {'title':'','rating':0,'tags':'','favorite':0}
def beat_save(folder,title='',rating=0,tags='',favorite=False):
    rating=int(rating)
    if not 0<=rating<=5:raise ValueError('Оценка 0–5')
    write('INSERT INTO beat_meta VALUES(?,?,?,?,?) ON CONFLICT(folder) DO UPDATE SET title=excluded.title,rating=excluded.rating,tags=excluded.tags,favorite=excluded.favorite',(str(Path(folder).resolve()),clean(title) if title.strip() else '',rating,clean(tags) if tags.strip() else '',int(bool(favorite))))

# A bounded typed mission runner: no shell, AI generated execution, file deletion or external sending.
def parse_mission(text):
    result=[]
    for line in text.splitlines():
        if not line.strip():continue
        parts=line.strip().split('|',2);kind=parts[0].strip().lower()
        if kind=='note' and len(parts)==3:result.append(('note',clean(parts[1]),clean(parts[2],2000)))
        elif kind=='task' and len(parts)==3:
            due=datetime.fromisoformat(parts[2].strip());
            if due.tzinfo:raise ValueError('Используй местное время')
            result.append(('task',clean(parts[1]),due.isoformat(timespec='minutes')))
        elif kind=='timer' and len(parts)==3 and parts[2].strip().isdigit() and 1<=int(parts[2])<=1440:result.append(('timer',clean(parts[1]),int(parts[2])))
        else:raise ValueError('Допустимы note|название|текст, task|название|ГГГГ-ММ-ДД ЧЧ:ММ, timer|название|минуты')
    if not 1<=len(result)<=20:raise ValueError('От 1 до 20 действий')
    return result

def mission(title,text):
    parse_mission(text);return write('INSERT INTO missions(title,steps) VALUES(?,?)',(clean(title),text))
def missions():return rows('SELECT * FROM missions ORDER BY id DESC')
def run_mission(i,cancel=None):
    import mark3_data as d, mark4_services as m
    found=rows('SELECT * FROM missions WHERE id=?',(int(i),))
    if not found:raise ValueError('Сценарий не найден')
    r=found[0];ops=parse_mission(r['steps']);done=[]
    try:
        for kind,name,arg in ops:
            if cancel and cancel.is_set():done.append('Отменено; предыдущие шаги сохранены.');break
            if kind=='note':num=d.add_note(name,arg)
            elif kind=='task':num=d.add_task(name,arg)
            else:num=m.alarm(name,arg*60)
            done.append(f'OK {kind}: {name} #{num}')
    except Exception as e:done.append('Остановлено: '+str(e))
    report='\n'.join(done);write('INSERT INTO mission_runs(mission,title,at,result) VALUES(?,?,?,?)',(i,r['title'],now(),report));return report

def mission_runs():return rows('SELECT * FROM mission_runs ORDER BY id DESC LIMIT 50')

def summary():
    p=projects();h=habits();s=sessions();return {'projects':len(p),'steps':sum(x['total'] for x in p),'completed':sum(x['completed'] for x in p),'habits':sum(x['done'] for x in h),'habit_total':len(h),'docs':len(documents()),'minutes':sum(session_seconds(x) for x in s if datetime.fromtimestamp(x['start']).date()==date.today())//60,'active':next((x for x in s if x['finish'] is None),None)}

def backup():
    """Consistent SQLite snapshots (not copying live DB files). No tokens/config or models."""
    import mark3_data as d,mark4_services as m
    EXPORT.mkdir(exist_ok=True);target=EXPORT/('ULTRON_data_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.zip')
    with connect():pass
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td);files=[]
        for path in (DB,d.DB,m.DB):
            if not Path(path).is_file():continue
            out=tmp/Path(path).name
            with closing(sqlite3.connect(path,timeout=8)) as src,closing(sqlite3.connect(out)) as dst:src.backup(dst);assert dst.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            files.append(out)
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            for p in files:z.write(p,p.name)
            z.writestr('manifest.json',json.dumps(hashes))
    verify_backup(target);return target

def verify_backup(path):
    with zipfile.ZipFile(path) as z:
        if z.testzip():raise ValueError('Ошибка ZIP')
        hashes=json.loads(z.read('manifest.json'))
        if not hashes or set(z.namelist())!=set(hashes)|{'manifest.json'}:raise ValueError('Некорректный манифест')
        for n,h in hashes.items():
            if Path(n).name!=n or hashlib.sha256(z.read(n)).hexdigest()!=h:raise ValueError('SHA-256 не совпадает')
    return len(hashes)

def export_report(text,kind='report'):
    if SECRET.search(text):raise ValueError('Экспорт содержит возможный секрет')
    EXPORT.mkdir(exist_ok=True);p=EXPORT/(kind+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.txt');p.write_text(text,encoding='utf-8');return p

def route(t):
    if t in ('сводка альтрон','статус альтрон','статус альтрона'):return ('summary',None)
    if t in ('мои проекты','проекты альтрон'):return ('projects',None)
    if t in ('начни рабочую сессию','начни фокус сессию'):return ('start','Рабочая сессия')
    if t in ('заверши рабочую сессию','заверши фокус сессию'):return ('stop',None)
    if t in ('мои привычки','привычки сегодня'):return ('habits',None)
    if t=='резервная копия альтрон':return ('backup',None)
    p=re.fullmatch(r'найди в документах (.{1,160})',t)
    if p:return ('search',p[1])
    return None

def dispatch(arg,cancel=None):
    op,value=arg
    if cancel and cancel.is_set():return 'Отменено'
    if op=='summary':
        s=summary();return f"Альтрон: проектов {s['projects']}, шагов {s['completed']} из {s['steps']}, привычек сегодня {s['habits']} из {s['habit_total']}, минут работы {s['minutes']}."
    if op=='projects':return '\n'.join(f"{p['title']} — {p['completed']}/{p['total']}" for p in projects()[:15]) or 'Проектов пока нет.'
    if op=='habits':return '\n'.join(('✓ ' if h['done'] else '○ ')+h['title'] for h in habits()[:20]) or 'Привычек пока нет.'
    if op=='start':session_start(value);return 'Сессия начата.'
    if op=='stop':return 'Сессия завершена.' if session_stop() else 'Нет активной сессии.'
    if op=='backup':return 'Проверенная копия: '+backup().name
    if op=='search':return '\n'.join(f'{r[2]}: {r[3]}' for r in search(value,5)) or 'Совпадений нет.'
    raise ValueError('Неизвестная команда ULTRON')
