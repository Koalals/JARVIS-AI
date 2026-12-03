"""Read-only reports over ULTRON 1.0 data. Demo data lives only in memory."""
from contextlib import closing, contextmanager
import sqlite3
from .registry import register

@contextmanager
def database(raw):
    import ultron_hub as hub
    mode = raw.strip().casefold()
    if mode == 'демо':
        with closing(sqlite3.connect(':memory:')) as c:
            c.executescript(hub.SCHEMA)
            c.executescript("\n            INSERT INTO projects VALUES(1,'Релиз','Сингл','2026-01-01'),(2,'Дом','','2026-01-02');\n            INSERT INTO steps VALUES(1,1,'Свести',1,1),(2,1,'Обложка',0,1);\n            INSERT INTO links VALUES(1,1,'Материалы','example');\n            INSERT INTO habits VALUES(1,'Практика'),(2,'Чтение');\n            INSERT INTO habit_days VALUES(1,'2026-01-01'),(1,'2026-01-02');\n            INSERT INTO sessions VALUES(1,1,'Сведение',100,700),(2,1,'Сведение',1000,2200);\n            INSERT INTO beat_meta VALUES('demo','Демо',4,'drill',1);\n            INSERT INTO missions VALUES(1,'Подготовка','note|x|y');\n            INSERT INTO mission_runs VALUES(1,1,'Подготовка','2026-01-01','OK note: x #1');\n            INSERT INTO docs VALUES(1,'demo.txt','студия','abc','demo.txt','2026-01-01');\n            ")
            yield c
    elif mode in ('', 'мои данные'):
        with hub.connect() as c:
            yield c
    else:
        raise ValueError('Введи «мои данные» или «демо»')
ops = [
    ('progress', 'Процент выполнения по каждому проекту', 'SELECT p.title,round(100.0*sum(coalesce(s.done,0))/max(1,count(s.id)),1) FROM projects p LEFT JOIN steps s ON s.project=p.id GROUP BY p.id ORDER BY p.id', [['Релиз', 50], ['Дом', 0]]),
    ('empty', 'Проекты без шагов', 'SELECT p.title FROM projects p WHERE NOT EXISTS (SELECT 1 FROM steps s WHERE s.project=p.id) ORDER BY p.id', [['Дом']]),
    ('nogoal', 'Проекты с незаполненной целью', "SELECT title FROM projects WHERE trim(goal)='' ORDER BY id", [['Дом']]),
    ('nolinks', 'Проекты без прикреплённых ресурсов', 'SELECT p.title FROM projects p WHERE NOT EXISTS (SELECT 1 FROM links l WHERE l.project=p.id) ORDER BY p.id', [['Дом']]),
    ('urgent', 'Срочные незакрытые шаги с названием проекта', 'SELECT p.title,s.title FROM steps s JOIN projects p ON p.id=s.project WHERE s.priority=1 AND s.done=0 ORDER BY s.id', [['Релиз', 'Обложка']]),
    ('priorities', 'Распределение открытых шагов по приоритету', 'SELECT priority,count(*) FROM steps WHERE done=0 GROUP BY priority ORDER BY priority', [[1, 1]]),
    ('next', 'Ближайший незавершённый шаг каждого проекта', 'SELECT p.title,(SELECT s.title FROM steps s WHERE s.project=p.id AND s.done=0 ORDER BY priority,id LIMIT 1) FROM projects p ORDER BY p.id', [['Релиз', 'Обложка'], ['Дом', None]]),
    ('finished', 'Проекты со всеми выполненными шагами', 'SELECT p.title FROM projects p JOIN steps s ON s.project=p.id GROUP BY p.id HAVING min(s.done)=1 ORDER BY p.id', []),
    ('backlog', 'Размер очереди шагов по проектам', 'SELECT p.title,count(s.id) FROM projects p LEFT JOIN steps s ON s.project=p.id AND s.done=0 GROUP BY p.id ORDER BY count(s.id) DESC,p.id', [['Релиз', 1], ['Дом', 0]]),
    ('resources', 'Число ресурсов по проектам', 'SELECT p.title,count(l.id) FROM projects p LEFT JOIN links l ON l.project=p.id GROUP BY p.id ORDER BY p.id', [['Релиз', 1], ['Дом', 0]]),
    ('minutes', 'Завершённые минуты фокуса по проектам', 'SELECT p.title,round(sum(max(0,s.finish-s.start))/60,1) FROM sessions s JOIN projects p ON p.id=s.project WHERE s.finish IS NOT NULL GROUP BY p.id ORDER BY 2 DESC,p.id', [['Релиз', 30]]),
    ('average', 'Средняя длительность сессии по проектам в минутах', 'SELECT p.title,round(avg(max(0,s.finish-s.start))/60,1) FROM sessions s JOIN projects p ON p.id=s.project WHERE s.finish IS NOT NULL GROUP BY p.id ORDER BY p.id', [['Релиз', 15]]),
    ('longest', 'Самая длинная завершённая сессия в минутах', 'SELECT title,round((finish-start)/60,1) FROM sessions WHERE finish IS NOT NULL ORDER BY finish-start DESC,id LIMIT 1', [['Сведение', 20]]),
    ('unassigned', 'Завершённые сессии без привязки к проекту', 'SELECT title FROM sessions WHERE project IS NULL AND finish IS NOT NULL ORDER BY id DESC', []),
    ('topics', 'Самые частые темы сессий', 'SELECT title,count(*) FROM sessions GROUP BY title ORDER BY 2 DESC,title LIMIT 20', [['Сведение', 2]]),
    ('habitfreq', 'Число отметок каждой привычки', 'SELECT h.title,count(d.day) FROM habits h LEFT JOIN habit_days d ON d.habit=h.id GROUP BY h.id ORDER BY 2 DESC,h.id', [['Практика', 2], ['Чтение', 0]]),
    ('habitlast', 'Последняя отметка каждой привычки', 'SELECT h.title,max(d.day) FROM habits h LEFT JOIN habit_days d ON d.habit=h.id GROUP BY h.id ORDER BY h.id', [['Практика', '2026-01-02'], ['Чтение', None]]),
    ('habitnew', 'Привычки без единой отметки', 'SELECT h.title FROM habits h WHERE NOT EXISTS(SELECT 1 FROM habit_days d WHERE d.habit=h.id) ORDER BY h.id', [['Чтение']]),
    ('habitmonth', 'Активность привычек по месяцам', 'SELECT substr(day,1,7),count(*) FROM habit_days GROUP BY 1 ORDER BY 1 DESC', [['2026-01', 2]]),
    ('favorites', 'Избранные биты по рейтингу', 'SELECT title,rating FROM beat_meta WHERE favorite=1 ORDER BY rating DESC,title,folder', [['Демо', 4]]),
    ('ratings', 'Распределение оценок битов', 'SELECT rating,count(*) FROM beat_meta GROUP BY rating ORDER BY rating DESC', [[4, 1]]),
    ('untagged', 'Биты с незаполненными тегами', "SELECT coalesce(nullif(title,''),folder) FROM beat_meta WHERE trim(tags)='' ORDER BY folder", []),
    ('usage', 'Частота запуска сценариев', 'SELECT m.title,count(r.id) FROM missions m LEFT JOIN mission_runs r ON r.mission=m.id GROUP BY m.id ORDER BY 2 DESC,m.id', [['Подготовка', 1]]),
    ('docsizes', 'Крупнейшие документы по числу символов', 'SELECT title,length(body) FROM docs ORDER BY 2 DESC,id LIMIT 20', [['demo.txt', 6]]),
    ('docnames', 'Повторяющиеся имена импортированных документов', 'SELECT title,count(*) FROM docs GROUP BY title HAVING count(*)>1 ORDER BY 2 DESC,title', []),
]

def report(sql):

    def run(raw):
        with database(raw) as c:
            return [list(row) for row in c.execute(sql)]
    return run
register('Отчёты Джарвиса', 'hub', '«мои данные» читает твою базу. «демо» показывает отчёт на учебном проекте.', [(k, t, report(q), 'демо', e) for k, t, q, e in ops])
