"""Improved ULTRON 1.0 hub functions; original schema and databases remain unchanged."""
from __future__ import annotations
from datetime import datetime,date,timedelta
from contextlib import closing
import heapq,sqlite3,hashlib,zipfile,tempfile,json,re,time
from pathlib import Path
import ultron_hub as h
import ultron_forge as f

# SQLite indexes created lazily on the existing database; no destructive migration.
_original_connect=h.connect
from contextlib import contextmanager
@contextmanager
def connect():
    with _original_connect() as c:
        c.execute('CREATE INDEX IF NOT EXISTS forge_steps_project ON steps(project,done,priority)')
        c.execute('CREATE INDEX IF NOT EXISTS forge_links_project ON links(project)')
        c.execute('CREATE INDEX IF NOT EXISTS forge_habit_day ON habit_days(day,habit)')
        c.execute('CREATE INDEX IF NOT EXISTS forge_sessions_finish ON sessions(finish,start)')
        yield c

def projects():
    return h.rows('SELECT p.*,COALESCE(a.total,0) total,COALESCE(a.completed,0) completed FROM projects p LEFT JOIN (SELECT project,count(*) total,sum(CASE WHEN done=1 THEN 1 ELSE 0 END) completed FROM steps GROUP BY project) a ON a.project=p.id ORDER BY p.id DESC')

def habits():
    today=date.today();out=h.rows('SELECT * FROM habits ORDER BY id');days={}
    for r in h.rows('SELECT habit,day FROM habit_days WHERE day<=?',(today.isoformat(),)):days.setdefault(r['habit'],set()).add(r['day'])
    for r in out:
        d=days.get(r['id'],set());n=0;t=today if today.isoformat() in d else today-timedelta(days=1)
        while t.isoformat() in d:n+=1;t-=timedelta(days=1)
        r.update(done=today.isoformat() in d,streak=n,week=sum((today-timedelta(days=i)).isoformat() in d for i in range(7)))
    return out

def search(q,limit=35):
    terms=tuple(dict.fromkeys(re.findall(r'\w+',h.clean(q,160).casefold())))
    if not terms:raise ValueError('Укажи слова для поиска')
    if not 1<=int(limit)<=100:raise ValueError('Лимит поиска 1–100')
    result=[]
    # Iterate all docs without loading every body into memory or silently dropping older documents.
    with h.connect() as c:
        for r in c.execute('SELECT id,title,body FROM docs ORDER BY id DESC'):
            title=r['title'].casefold();body=r['body'].casefold();text=title+' '+body
            if not all(t in text for t in terms):continue
            score=sum(body.count(t)+4*title.count(t) for t in terms)
            pos=[body.find(t) for t in terms if t in body];idx=max(0,min(pos)-80) if pos else 0
            item=(score,r['id'],r['title'],r['body'][idx:idx+420]);
            if len(result)<limit:heapq.heappush(result,item)
            elif item>result[0]:heapq.heapreplace(result,item)
    return sorted(result,reverse=True)

def doc_import(path):
    p=Path(path).resolve(strict=True)
    if p.suffix.lower() not in {'.txt','.md','.csv','.json','.log','.py','.js','.ts','.html','.yaml','.yml','.ini','.sql','.rs','.cpp','.tsv','.toml','.xml','.css','.c','.h','.java'} or not p.is_file():raise ValueError('Выбери текстовый UTF-8 файл до 1 МБ.')
    with p.open('rb') as stream:raw=stream.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError('Файл больше 1 МБ.')
    body=raw.decode('utf-8-sig',errors='strict');h.clean(body,1_048_576)
    if '\x00' in body:raise ValueError('Двоичные данные')
    sha=hashlib.sha256(raw).hexdigest()
    with h.connect() as c:
        c.execute('INSERT OR IGNORE INTO docs(title,body,sha,source,created) VALUES(?,?,?,?,?)',(h.clean(p.name),body,sha,str(p),h.now()));return c.execute('SELECT id FROM docs WHERE sha=?',(sha,)).fetchone()[0]

def summary():
    p=h.projects();hab=h.habits();now=time.time();start=datetime.combine(date.today(),datetime.min.time()).timestamp();end=min(now,datetime.combine(date.today()+timedelta(days=1),datetime.min.time()).timestamp())
    ss=h.rows('SELECT * FROM sessions WHERE start<? AND (finish IS NULL OR finish>?)',(end,start));seconds=sum(max(0,min(end,x['finish'] if x['finish'] is not None else now)-max(start,x['start'])) for x in ss)
    active=h.rows('SELECT * FROM sessions WHERE finish IS NULL ORDER BY id DESC LIMIT 1');docs=h.rows('SELECT count(*) n FROM docs')[0]['n']
    return {'projects':len(p),'steps':sum(x['total'] for x in p),'completed':sum(x['completed'] for x in p),'habits':sum(x['done'] for x in hab),'habit_total':len(hab),'docs':docs,'minutes':int(seconds)//60,'active':active[0] if active else None}

def sha_stream(stream):
    d=hashlib.sha256()
    while True:
        b=stream.read(1024*1024)
        if not b:break
        d.update(b)
    return d.hexdigest()

def backup():
    import mark3_data as d,mark4_services as m
    h.EXPORT.mkdir(exist_ok=True);target=h.EXPORT/('ULTRON_forge_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.zip');tmpzip=target.with_suffix('.tmp')
    with h.connect():pass
    with f.connect():pass
    try:
        with tempfile.TemporaryDirectory() as td:
            files=[];hashes={}
            for i,path in enumerate((h.DB,d.DB,m.DB,f.DB)):
                if not Path(path).is_file():continue
                out=Path(td)/Path(path).name
                if out.exists():raise ValueError('Одинаковые имена баз данных.')
                with closing(sqlite3.connect(path,timeout=8)) as src,closing(sqlite3.connect(out)) as dst:
                    src.backup(dst)
                    if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Ошибка целостности базы '+out.name)
                with out.open('rb') as stream:hashes[out.name]=sha_stream(stream)
                files.append(out)
            with zipfile.ZipFile(tmpzip,'w',zipfile.ZIP_DEFLATED) as z:
                for p in files:z.write(p,p.name)
                z.writestr('manifest.json',json.dumps(hashes))
        verify_backup(tmpzip);tmpzip.replace(target);return target
    finally:tmpzip.unlink(missing_ok=True)

def verify_backup(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist();infos=z.infolist()
        if len(names)!=len(set(names)) or len(names)>20 or 'manifest.json' not in names or any(i.file_size>1024**3 for i in infos) or sum(i.file_size for i in infos)>2*1024**3 or z.getinfo('manifest.json').file_size>65536:raise ValueError('Некорректный архив или превышен лимит размера.')
        hashes=json.loads(z.read('manifest.json'))
        if not isinstance(hashes,dict) or not hashes or set(names)!=set(hashes)|{'manifest.json'}:raise ValueError('Некорректный манифест')
        for name,value in hashes.items():
            if not name or Path(name).name!=name or '/' in name or '\\' in name or not re.fullmatch(r'[0-9a-f]{64}',str(value)):raise ValueError('Недопустимая запись манифеста.')
            with z.open(name) as stream:
                if sha_stream(stream)!=value:raise ValueError('SHA-256 не совпадает')
    return len(hashes)

def apply():
    if getattr(h,'_forge_applied',False):return
    for name in ('connect','projects','habits','search','doc_import','summary','backup','verify_backup'):setattr(h,name,globals()[name])
    h._forge_applied=True
