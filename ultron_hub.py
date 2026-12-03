"""ULTRON local workspace. User-approved data only; no shell, arbitrary commands or network actions."""
from __future__ import annotations
from contextlib import contextmanager, closing
from datetime import date, datetime, timedelta
from pathlib import Path
import heapq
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
INDEXES = """
CREATE INDEX IF NOT EXISTS ul2_habit_day ON habit_days(day, habit);
CREATE INDEX IF NOT EXISTS ul2_session_time ON sessions(finish, start);
CREATE INDEX IF NOT EXISTS ul2_link_project ON links(project, id);
CREATE INDEX IF NOT EXISTS ul2_steps_progress ON steps(project, done, priority, id);
"""

@contextmanager
def connect():
    try:
        with closing(sqlite3.connect(DB, timeout=8)) as c:
            c.row_factory = sqlite3.Row
            c.execute('PRAGMA foreign_keys=ON')
            ready = c.execute("SELECT 1 FROM sqlite_master WHERE name='ul2_steps_progress' AND type='index'").fetchone()
            if not ready:
                c.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + INDEXES + 'COMMIT;')
            with c:
                yield c
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.connect', _ul2_error)
        raise

def clean(x,n=240):
    try:
        x=str(x).strip()
        if not x or len(x)>n or SECRET.search(x):raise ValueError('Пустое/слишком длинное значение или возможный секрет.')
        return x
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.clean', _ul2_error)
        raise

def now():
    try:
        return datetime.now().isoformat(timespec='seconds')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.now', _ul2_error)
        raise
def rows(sql,args=()):
    try:
        with connect() as c:return [dict(r) for r in c.execute(sql,args)]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.rows', _ul2_error)
        raise
def write(sql,args=()):
    try:
        with connect() as c:return c.execute(sql,args).lastrowid
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.write', _ul2_error)
        raise

def get(k,default=''):
    try:
        r=rows('SELECT value FROM prefs WHERE key=?',(k,));return r[0]['value'] if r else default
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.get', _ul2_error)
        raise

def set_pref(k,v):
    try:
        write('INSERT INTO prefs VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(str(k),str(v)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.set_pref', _ul2_error)
        raise

def project(title,goal=''):
    try:
        return write('INSERT INTO projects(title,goal,created) VALUES(?,?,?)',(clean(title),clean(goal,6000) if goal.strip() else '',now()))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.project', _ul2_error)
        raise
def projects():
    try:
        return rows('SELECT p.*, (SELECT count(*) FROM steps s WHERE s.project=p.id) total,(SELECT count(*) FROM steps s WHERE s.project=p.id AND s.done=1) completed FROM projects p ORDER BY id DESC')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.projects', _ul2_error)
        raise
def edit_project(i,title,goal=''):
    try:
        write('UPDATE projects SET title=?,goal=? WHERE id=?',(clean(title),clean(goal,6000) if goal.strip() else '',int(i)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.edit_project', _ul2_error)
        raise
def step(i,title,priority=2):
    try:
        if int(priority) not in (1,2,3):raise ValueError('Приоритет 1–3')
        return write('INSERT INTO steps(project,title,priority) VALUES(?,?,?)',(int(i),clean(title),int(priority)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.step', _ul2_error)
        raise
def steps(i):
    try:
        return rows('SELECT * FROM steps WHERE project=? ORDER BY done,priority,id',(int(i),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.steps', _ul2_error)
        raise
def toggle_step(i):
    try:
        write('UPDATE steps SET done=1-done WHERE id=?',(int(i),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.toggle_step', _ul2_error)
        raise
def link(i,path,label=''):
    try:
        p=Path(path).expanduser().resolve(strict=True)
        if not (p.is_dir() or p.is_file()):raise ValueError('Выбери файл или папку')
        return write('INSERT INTO links(project,label,path) VALUES(?,?,?)',(int(i),clean(label or p.name),str(p)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.link', _ul2_error)
        raise
def links(i):
    try:
        return rows('SELECT * FROM links WHERE project=? ORDER BY id',(int(i),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.links', _ul2_error)
        raise
def habit(title):
    try:
        return write('INSERT INTO habits(title) VALUES(?)',(clean(title),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.habit', _ul2_error)
        raise
def habits():
    try:
        today = date.today()
        today_iso = today.isoformat()
        week = {(today-timedelta(days=i)).isoformat() for i in range(7)}
        days_by_habit = collections.defaultdict(set)
        with connect() as c:
            out = [dict(row) for row in c.execute('SELECT * FROM habits ORDER BY id')]
            for habit_id, day in c.execute('SELECT habit,day FROM habit_days'):
                days_by_habit[habit_id].add(day)
        for row in out:
            days = days_by_habit[row['id']]
            done = today_iso in days
            cursor = today if done else today-timedelta(days=1)
            streak = 0
            while cursor.isoformat() in days:
                streak += 1
                cursor -= timedelta(days=1)
            row.update(done=done, streak=streak, week=len(week & days))
        return out
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.habits', _ul2_error)
        raise

def mark_habit(i,day=None):
    try:
        day=day or date.today().isoformat();date.fromisoformat(day)
        with connect() as c:
            if c.execute('DELETE FROM habit_days WHERE habit=? AND day=?',(int(i),day)).rowcount==0:c.execute('INSERT INTO habit_days VALUES(?,?)',(int(i),day))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.mark_habit', _ul2_error)
        raise
def session_start(title,project_id=None):
    try:
        with connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM sessions WHERE finish IS NULL').fetchone():raise ValueError('Сначала заверши активную сессию.')
            return c.execute('INSERT INTO sessions(project,title,start) VALUES(?,?,?)',(project_id,clean(title),time.time())).lastrowid
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.session_start', _ul2_error)
        raise

def session_stop():
    try:
        with connect() as c:return c.execute('UPDATE sessions SET finish=? WHERE finish IS NULL',(time.time(),)).rowcount
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.session_stop', _ul2_error)
        raise

def sessions():
    try:
        return rows('SELECT * FROM sessions ORDER BY id DESC LIMIT 200')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.sessions', _ul2_error)
        raise
def session_seconds(r):
    try:
        return max(0,int((r['finish'] if r['finish'] is not None else time.time())-r['start']))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.session_seconds', _ul2_error)
        raise
def doc_import(path):
    try:
        p=Path(path).resolve(strict=True)
        if p.suffix.lower() not in {'.txt','.md','.csv','.json','.log','.py','.js','.ts','.html','.yaml','.yml','.ini','.sql','.rs','.cpp'} or not p.is_file() or p.stat().st_size>1024*1024:raise ValueError('Текстовый файл до 1 МБ; PDF/DOCX не поддерживаются.')
        raw=p.read_bytes();body=raw.decode('utf-8-sig',errors='strict');clean(body,1_048_576)
        if '\x00' in body:raise ValueError('Двоичные данные')
        h=hashlib.sha256(raw).hexdigest()
        with connect() as c:
            c.execute('INSERT OR IGNORE INTO docs(title,body,sha,source,created) VALUES(?,?,?,?,?)',(clean(p.name),body,h,str(p),now()));return c.execute('SELECT id FROM docs WHERE sha=?',(h,)).fetchone()[0]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.doc_import', _ul2_error)
        raise

def documents():
    try:
        return rows('SELECT id,title,source,created,length(body) AS size FROM docs ORDER BY id DESC')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.documents', _ul2_error)
        raise
def document(i):
    try:
        r=rows('SELECT * FROM docs WHERE id=?',(int(i),));return r[0] if r else None
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.document', _ul2_error)
        raise

def search(q,limit=35):
    try:
        terms = re.findall(r'\w+', clean(q,160).casefold())
        if not terms:
            raise ValueError('Укажи слова для поиска')
        limit = max(0, int(limit))
        def matches(c):
            for ident,title,body in c.execute('SELECT id,title,body FROM docs'):
                folded = body.casefold()
                text = title.casefold()+' '+folded
                if all(word in text for word in terms):
                    start = max(0,folded.find(terms[0])-80)
                    yield sum(text.count(word) for word in terms),ident,title,body[start:start+420]
        with connect() as c:
            return heapq.nlargest(limit,matches(c))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.search', _ul2_error)
        raise

def preset_save(title,recipe):
    # Only whitelisted music configuration fields; no executable data.
    try:
        required={'genre','bpm','length','mood','prompt','key'}
        if set(recipe)!=required or not 30<=int(recipe['bpm'])<=300:raise ValueError('Некорректный пресет')
        for k,v in recipe.items():
            if k!='prompt' or v:clean(v,1000)
        write('INSERT INTO presets(title,recipe) VALUES(?,?) ON CONFLICT(title) DO UPDATE SET recipe=excluded.recipe',(clean(title),json.dumps(recipe,ensure_ascii=False)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.preset_save', _ul2_error)
        raise
def presets():
    try:
        return rows('SELECT * FROM presets ORDER BY title')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.presets', _ul2_error)
        raise
def beat_meta(folder):
    try:
        r=rows('SELECT * FROM beat_meta WHERE folder=?',(str(Path(folder).resolve()),));return r[0] if r else {'title':'','rating':0,'tags':'','favorite':0}
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.beat_meta', _ul2_error)
        raise
def beat_save(folder,title='',rating=0,tags='',favorite=False):
    try:
        rating=int(rating)
        if not 0<=rating<=5:raise ValueError('Оценка 0–5')
        write('INSERT INTO beat_meta VALUES(?,?,?,?,?) ON CONFLICT(folder) DO UPDATE SET title=excluded.title,rating=excluded.rating,tags=excluded.tags,favorite=excluded.favorite',(str(Path(folder).resolve()),clean(title) if title.strip() else '',rating,clean(tags) if tags.strip() else '',int(bool(favorite))))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.beat_save', _ul2_error)
        raise

# A bounded typed mission runner: no shell, AI generated execution, file deletion or external sending.
def parse_mission(text):
    try:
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
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.parse_mission', _ul2_error)
        raise

def mission(title,text):
    try:
        parse_mission(text);return write('INSERT INTO missions(title,steps) VALUES(?,?)',(clean(title),text))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.mission', _ul2_error)
        raise
def missions():
    try:
        return rows('SELECT * FROM missions ORDER BY id DESC')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.missions', _ul2_error)
        raise
def run_mission(i,cancel=None):
    try:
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
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.run_mission', _ul2_error)
        raise

def mission_runs():
    try:
        return rows('SELECT * FROM mission_runs ORDER BY id DESC LIMIT 50')
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.mission_runs', _ul2_error)
        raise

def summary():
    try:
        today = date.today()
        begin = datetime.combine(today,datetime.min.time()).timestamp()
        end = time.time()
        with connect() as c:
            c.execute('BEGIN')
            record = c.execute("""SELECT
            (SELECT count(*) FROM projects) AS projects,
            (SELECT count(*) FROM steps) AS steps,
            (SELECT count(*) FROM steps WHERE done=1) AS completed,
            (SELECT count(*) FROM habit_days WHERE day=?) AS habits,
            (SELECT count(*) FROM habits) AS habit_total,
            (SELECT count(*) FROM docs) AS docs,
            (SELECT CAST(COALESCE(sum(max(0,min(coalesce(finish,?),?)-max(start,?))),0)/60 AS INTEGER)
             FROM sessions WHERE (finish IS NULL OR finish>?) AND start<?) AS minutes""",
                (today.isoformat(),end,end,begin,begin,end)).fetchone()
            active = c.execute('SELECT * FROM sessions WHERE finish IS NULL ORDER BY id DESC LIMIT 1').fetchone()
            return {**dict(record),'active':dict(active) if active else None}
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.summary', _ul2_error)
        raise

def backup():
    """Consistent SQLite snapshots (not copying live DB files). No tokens/config or models."""
    try:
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
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.backup', _ul2_error)
        raise

def verify_backup(path):
    try:
        with zipfile.ZipFile(path) as z:
            if z.testzip():raise ValueError('Ошибка ZIP')
            hashes=json.loads(z.read('manifest.json'))
            if not hashes or set(z.namelist())!=set(hashes)|{'manifest.json'}:raise ValueError('Некорректный манифест')
            for n,h in hashes.items():
                if Path(n).name!=n or hashlib.sha256(z.read(n)).hexdigest()!=h:raise ValueError('SHA-256 не совпадает')
        return len(hashes)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.verify_backup', _ul2_error)
        raise

def export_report(text,kind='report'):
    try:
        if SECRET.search(text):raise ValueError('Экспорт содержит возможный секрет')
        EXPORT.mkdir(exist_ok=True);p=EXPORT/(kind+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.txt');p.write_text(text,encoding='utf-8');return p
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.export_report', _ul2_error)
        raise

def route(t):
    try:
        if t in ('сводка альтрон','статус альтрон','статус альтрона'):return ('summary',None)
        if t in ('мои проекты','проекты альтрон'):return ('projects',None)
        if t in ('начни рабочую сессию','начни фокус сессию'):return ('start','Рабочая сессия')
        if t in ('заверши рабочую сессию','заверши фокус сессию'):return ('stop',None)
        if t in ('мои привычки','привычки сегодня'):return ('habits',None)
        if t=='резервная копия альтрон':return ('backup',None)
        p=re.fullmatch(r'найди в документах (.{1,160})',t)
        if p:return ('search',p[1])
        return None
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.route', _ul2_error)
        raise

def dispatch(arg,cancel=None):
    try:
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
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ultron_hub.dispatch', _ul2_error)
        raise
