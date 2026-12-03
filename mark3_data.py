"""Local command-center data. No network, external API keys, or hidden executions."""
from contextlib import contextmanager, closing
from datetime import datetime, date, timedelta
from pathlib import Path
import sqlite3, re
ROOT=Path(__file__).resolve().parent
DB=ROOT/'mark3_data.sqlite3'

@contextmanager
def connect(path=None):
    try:
        with closing(sqlite3.connect(path or DB,timeout=4)) as c:
            c.row_factory=sqlite3.Row
            with c:
                if not c.execute("SELECT 1 FROM sqlite_master WHERE name='ul2_tasks_day'").fetchone():
                    c.execute('CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, due TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)')
                    c.execute('CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL)')
                    c.execute('CREATE INDEX IF NOT EXISTS ul2_tasks_queue ON tasks(done,due,id)')
                    c.execute('CREATE INDEX IF NOT EXISTS ul2_tasks_day ON tasks(substr(due,1,10),done,due,id)')
                yield c
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.connect', _ul2_error)
        raise

def add_task(title,due):
    try:
        title=title.strip();due=datetime.fromisoformat(due).replace(second=0,microsecond=0)
        if due.tzinfo is not None or not title or len(title)>240:raise ValueError('Укажи название (до 240 символов) и местное время.')
        with connect() as c:return c.execute('INSERT INTO tasks(title,due) VALUES (?,?)',(title,due.isoformat(timespec='minutes'))).lastrowid
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.add_task', _ul2_error)
        raise

def tasks(day=None):
    try:
        with connect() as c:
            if day is not None:return [dict(r) for r in c.execute('SELECT * FROM tasks WHERE substr(due,1,10)=? ORDER BY done,due,id',(day,))]
            return [dict(r) for r in c.execute('SELECT * FROM tasks ORDER BY done,due,id')]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.tasks', _ul2_error)
        raise

def task_done(i,done=True):
    try:
        with connect() as c:c.execute('UPDATE tasks SET done=? WHERE id=?',(int(bool(done)),int(i)))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.task_done', _ul2_error)
        raise

def delete_task(i):
    try:
        with connect() as c:c.execute('DELETE FROM tasks WHERE id=?',(int(i),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.delete_task', _ul2_error)
        raise

def add_note(title,body):
    try:
        title=title.strip();body=body.strip()
        if not title or not body or len(title)>160 or len(body)>20000:raise ValueError('Название до 160, текст до 20 000 символов.')
        with connect() as c:return c.execute('INSERT INTO notes(title,body,created) VALUES (?,?,?)',(title,body,datetime.now().isoformat(timespec='minutes'))).lastrowid
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.add_note', _ul2_error)
        raise

def notes():
    try:
        with connect() as c:return [dict(r) for r in c.execute('SELECT * FROM notes ORDER BY id DESC')]
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.notes', _ul2_error)
        raise

def delete_note(i):
    try:
        with connect() as c:c.execute('DELETE FROM notes WHERE id=?',(int(i),))
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.delete_note', _ul2_error)
        raise

def snapshot():
    try:
        with connect() as c:
            c.execute('BEGIN')
            ts=[dict(r) for r in c.execute('SELECT * FROM tasks ORDER BY done,due,id')]
            note_count=c.execute('SELECT count(*) FROM notes').fetchone()[0]
        now=datetime.now().isoformat(timespec='minutes');today=date.today().isoformat()
        return {'tasks':ts,'today':[t for t in ts if t['due'].startswith(today)],'overdue':[t for t in ts if not t['done'] and t['due']<=now],'notes':note_count}
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.snapshot', _ul2_error)
        raise

def route(text):
    try:
        if text in ('мои задачи','покажи задачи','задачи на сегодня','брифинг','сводка дня','дай сводку'):return ('mark3_tasks',text)
        # Explicit, deterministic phrase only; no inference of ambiguous dates.
        m=re.fullmatch(r'добавь задачу (.{1,240}) на (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})',text)
        if m:return ('mark3_add',(m[1],m[2]+'T'+m[3]))
        m=re.fullmatch(r'(?:напомни(?: мне)?|добавь задачу) (.{1,240}) через (\d{1,3}|одну|один|две|два|три|четыре|пять|шесть|семь|восемь|девять|десять|пятнадцать|двадцать|тридцать|сорок|шестьдесят) (минуту|минуты|минут|час|часа|часов)',text)
        if m:
            words={'одну':1,'один':1,'две':2,'два':2,'три':3,'четыре':4,'пять':5,'шесть':6,'семь':7,'восемь':8,'девять':9,'десять':10,'пятнадцать':15,'двадцать':20,'тридцать':30,'сорок':40,'шестьдесят':60}
            n=int(m[2]) if m[2].isdigit() else words[m[2]]
            if m[3].startswith('час'):n*=60
            if 1<=n<=10080:return ('mark3_add',(m[1],(datetime.now()+timedelta(minutes=n)).isoformat(timespec='minutes')))
        m=re.fullmatch(r'(?:найди в заметках|поиск в заметках) (.{1,160})',text)
        if m:return ('mark3_notes',m[1])
        return None
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.route', _ul2_error)
        raise

def dispatch(op,arg):
    try:
        if op=='mark3_notes':
            from jarvis_ai import SECRET
            found=[n for n in notes() if arg.casefold() in (n['title']+' '+n['body']).casefold() and not SECRET.search(n['title']+' '+n['body'])]
            return ('Найдено: '+str(len(found))+'\n'+'\n'.join(n['title']+' — '+n['body'][:250] for n in found[:5])) if found else 'Заметки не найдены.'
        if op=='mark3_add':
            try:
                from jarvis_ai import SECRET
                if SECRET.search(arg[0]):return 'Не сохраняю потенциально секретные данные голосовой командой.'
                add_task(*arg);return 'Задача добавлена: '+arg[0]+'; '+arg[1].replace('T',' ')+'.'
            except ValueError:return 'Неверная дата или время. Формат: ГГГГ-ММ-ДД ЧЧ:ММ.'
        s=snapshot();rows=s['today'] if arg=='задачи на сегодня' else [t for t in s['tasks'] if not t['done']]
        result='Задач на сегодня: '+str(len(s['today']))+'. Просрочено: '+str(len(s['overdue']))+'.'
        if rows:result+='\n'+'\n'.join(t['due'].replace('T',' ')+' — '+t['title'] for t in rows[:8])
        if arg in ('брифинг','сводка дня','дай сводку'):
            from mark2_services import stats,stats_text
            result+='\n'+stats_text(stats())
        return result
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('mark3_data.dispatch', _ul2_error)
        raise
