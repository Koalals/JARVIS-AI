"""Deterministic, bounded text-in/text-out tools. No external dependencies."""
from __future__ import annotations
import base64, binascii, collections, csv, datetime as dt, hashlib, html, io, json, math, re, statistics, textwrap, urllib.parse, zlib
from dataclasses import dataclass

@dataclass(frozen=True)
class Local:
    id: str
    category: str
    title: str
    hint: str
    example: str
    expected: str
    fn: object

TOOLS=[]
def register(group, title, hint, example, expected, fn):
    TOOLS.append(Local(f'L{len(TOOLS)+1:03d}',group,title,hint,example,expected,fn))

def dump(v):return json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False)
def scalar(v):return format(v,'.12g') if isinstance(v,float) else str(v)
def lines(s):return s.splitlines()
def wordlist(s):return re.findall(r'[^\W_]+(?:[-’\'][^\W_]+)*',s,flags=re.UNICODE)
def jload(s):
    def pairs(xs):
        d={}
        for k,v in xs:
            if k in d:raise ValueError('Повторяющийся ключ JSON: '+k)
            d[k]=v
        return d
    def bad(v):raise ValueError('Недопустимое число JSON: '+v)
    return json.loads(s,object_pairs_hook=pairs,parse_constant=bad)
def obj(s):
    d=jload(s)
    if not isinstance(d,dict):raise ValueError('Нужен JSON-объект.')
    return d

def clean_lines(s):return '\n'.join(x.strip() for x in lines(s))
def wrap(s):return '\n'.join(textwrap.fill(x,width=72,break_long_words=False,break_on_hyphens=False) for x in lines(s))
g='Текст · оформление'
for args in [
 ('Убрать пробелы по краям строк','Любой текст',' a  \n b ','a\nb',clean_lines),
 ('Сжать пробелы и табуляцию','Любой текст','a   b\t c','a b c',lambda s:re.sub(r'[^\S\n\r]+',' ',s)),
 ('Удалить пустые строки','Любой текст','a\n \n\nb','a\nb',lambda s:'\n'.join(x for x in lines(s) if x.strip())),
 ('ВЕРХНИЙ РЕГИСТР','Любой текст','Привет','ПРИВЕТ',str.upper),
 ('нижний регистр','Любой текст','ПРИВЕТ','привет',str.lower),
 ('Начальные прописные','Любой текст','привет мир','Привет Мир',str.title),
 ('Нумерованный список','Один пункт на строку','А\nБ','1. А\n2. Б',lambda s:'\n'.join(f'{i}. {x}' for i,x in enumerate(lines(s),1))),
 ('Маркированный список','Один пункт на строку','А\nБ','• А\n• Б',lambda s:'\n'.join('• '+x for x in lines(s))),
 ('Чек-лист Markdown','Один пункт на строку','А\nБ','- [ ] А\n- [ ] Б',lambda s:'\n'.join('- [ ] '+x for x in lines(s))),
 ('Перенос строк по 72 символа','Любой текст','abc def','abc def',wrap),
]:register(g,*args)
g='Текст · списки'
for args in [
 ('Уникальные строки','Один элемент на строку','b\na\nb','b\na',lambda s:'\n'.join(dict.fromkeys(lines(s)))),
 ('Сортировать строки A–Я','Один элемент на строку','b\na','a\nb',lambda s:'\n'.join(sorted(lines(s),key=str.casefold))),
 ('Сортировать строки Я–A','Один элемент на строку','a\nb','b\na',lambda s:'\n'.join(sorted(lines(s),key=str.casefold,reverse=True))),
 ('Развернуть порядок строк','Один элемент на строку','a\nb','b\na',lambda s:'\n'.join(reversed(lines(s)))),
 ('Найти повторяющиеся строки','Один элемент на строку','a\nb\na','a',lambda s:'\n'.join(x for x,n in collections.Counter(lines(s)).items() if n>1)),
 ('Найти строки без повторов','Один элемент на строку','a\nb\na','b',lambda s:'\n'.join(x for x,n in collections.Counter(lines(s)).items() if n==1)),
 ('Частота строк','Один элемент на строку','a\nb\na','2\ta\n1\tb',lambda s:'\n'.join(f'{n}\t{x}' for x,n in collections.Counter(lines(s)).most_common())),
 ('Отсортировать по длине','Один элемент на строку','aaa\nb\ncc','b\ncc\naaa',lambda s:'\n'.join(sorted(lines(s),key=len))),
 ('Объединить через запятую','Один элемент на строку','a\nb','a, b',lambda s:', '.join(lines(s))),
 ('Разделить список по запятым','Элементы через запятую','a, b','a\nb',lambda s:'\n'.join(x.strip() for x in s.split(','))),
]:register(g,*args)
g='Текст · анализ'
for args in [
 ('Количество символов','Любой текст','abc','3',lambda s:str(len(s))),
 ('Количество слов','Любой текст','Привет мир','2',lambda s:str(len(wordlist(s)))),
 ('Количество строк','Любой текст','a\nb','2',lambda s:str(len(lines(s)))),
 ('Размер в UTF-8','Любой текст','Я','2',lambda s:str(len(s.encode('utf-8')))),
 ('Количество абзацев','Абзацы через пустую строку','a\n\nb','2',lambda s:str(len([x for x in re.split(r'\n\s*\n',s.strip()) if x]))),
 ('Уникальные слова','Любой текст','A a B','a\nb',lambda s:'\n'.join(dict.fromkeys(x.casefold() for x in wordlist(s)))),
 ('Частотность слов','Любой текст','A a B','2\ta\n1\tb',lambda s:'\n'.join(f'{n}\t{x}' for x,n in collections.Counter(x.casefold() for x in wordlist(s)).most_common())),
 ('Средняя длина слова','Любой текст','ab cdef','3',lambda s:scalar(statistics.mean(map(len,wordlist(s))) if wordlist(s) else 0)),
 ('Оценка времени чтения','При 200 словах/мин, секунды','one two three four','1.2',lambda s:scalar(len(wordlist(s))*60/200)),
 ('Найти числа в тексте','Любой текст','x -3.2 and 42','-3.2\n42',lambda s:'\n'.join(re.findall(r'[-+]?\d+(?:[.,]\d+)?',s))),
]:register(g,*args)

def flat(value,prefix='$',out=None):
    if out is None:out={}
    if isinstance(value,dict) and value:
        for k,v in value.items():flat(v,prefix+'['+json.dumps(k,ensure_ascii=False)+']',out)
    elif isinstance(value,list) and value:
        for i,v in enumerate(value):flat(v,f'{prefix}[{i}]',out)
    else:out[prefix]=value
    return out

def kind(v):return 'null' if v is None else 'boolean' if isinstance(v,bool) else 'number' if isinstance(v,(int,float)) else 'string' if isinstance(v,str) else 'object' if isinstance(v,dict) else 'array'
def sorted_array(s):
    a=jload(s)
    if not isinstance(a,list) or any(isinstance(v,(dict,list)) for v in a):raise ValueError('Нужен массив скалярных значений.')
    return dump(sorted(a,key=lambda x:(kind(x),x if isinstance(x,(int,float,str)) else 0)))
g='Данные · JSON'
for args in [
 ('Форматировать JSON','Корректный JSON','{"x":1}',dump({'x':1}),lambda s:dump(jload(s))),
 ('Сжать JSON','Корректный JSON','{ "x" : 1 }','{"x":1}',lambda s:json.dumps(jload(s),ensure_ascii=False,separators=(',',':'),allow_nan=False)),
 ('Проверить синтаксис JSON','Корректный JSON','[1,2]','JSON корректен.',lambda s:(jload(s),'JSON корректен.')[1]),
 ('Список ключей JSON','JSON-объект','{"x":1,"y":2}','x\ny',lambda s:'\n'.join(obj(s))),
 ('Список значений JSON','JSON-объект','{"x":1}',dump([1]),lambda s:dump(list(obj(s).values()))),
 ('Типы значений JSON','JSON-объект','{"x":1,"y":true}',dump({'x':'number','y':'boolean'}),lambda s:dump({k:kind(v) for k,v in obj(s).items()})),
 ('Развернуть вложенный JSON','JSON-объект или массив','{"x":[1]}',dump({'$["x"][0]':1}),lambda s:dump(flat(jload(s)))),
 ('Список путей JSON','JSON-объект или массив','{"x":1}','$["x"]',lambda s:'\n'.join(flat(jload(s)))),
 ('Сортировать ключи JSON','Корректный JSON','{"b":2,"a":1}',dump({'a':1,'b':2}),lambda s:json.dumps(jload(s),ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)),
 ('Сортировать скалярный массив','JSON-массив строк или чисел','["b","a"]',dump(['a','b']),sorted_array),
]:register(g,*args)

def csv_rows(s):
    rows=list(csv.reader(io.StringIO(s),strict=True))
    if not rows or not rows[0] or len(rows)>20000 or len(rows[0])>200 or any(len(r)!=len(rows[0]) for r in rows):raise ValueError('Нужна прямоугольная CSV-таблица до 20 000 строк и 200 столбцов.')
    return rows

def csv_text(rows,delimiter=','):
    o=io.StringIO();csv.writer(o,delimiter=delimiter,lineterminator='\n').writerows(rows);return o.getvalue().rstrip('\n')
def csv_json(s):
    r=csv_rows(s);h=r[0]
    if len(set(h))!=len(h) or not all(h):raise ValueError('Заголовки должны быть непустыми и уникальными.')
    return dump([dict(zip(h,x)) for x in r[1:]])
def json_csv(s):
    a=jload(s)
    if not isinstance(a,list) or not a or not all(isinstance(x,dict) for x in a):raise ValueError('Нужен непустой массив JSON-объектов.')
    h=list(a[0]);
    if not h or any(set(x)!=set(h) for x in a):raise ValueError('У всех объектов должны совпадать ключи.')
    return csv_text([h]+[[json.dumps(x[k],ensure_ascii=False) if isinstance(x[k],(dict,list)) else x[k] for k in h] for x in a])
g='Данные · CSV'
for args in [
 ('Размер таблицы','CSV с заголовками','a,b\n1,2','Строк данных: 1\nСтолбцов: 2',lambda s:(lambda r:f'Строк данных: {len(r)-1}\nСтолбцов: {len(r[0])}')(csv_rows(s))),
 ('CSV → JSON','CSV с уникальными заголовками','a,b\n1,2',dump([{'a':'1','b':'2'}]),csv_json),
 ('JSON → CSV','Массив объектов с одинаковыми ключами','[{"a":1,"b":2}]','a,b\n1,2',json_csv),
 ('Транспонировать CSV','Прямоугольная CSV','a,b\n1,2','a,1\nb,2',lambda s:csv_text(zip(*csv_rows(s)))),
 ('Удалить дубли строк CSV','CSV с заголовками','a\n1\n1','a\n1',lambda s:(lambda r:csv_text([r[0]]+list(dict.fromkeys(tuple(x) for x in r[1:]))))(csv_rows(s))),
 ('Сортировка CSV по первому столбцу','CSV с заголовками','a\n2\n1','a\n1\n2',lambda s:(lambda r:csv_text([r[0]]+sorted(r[1:],key=lambda x:x[0].casefold())))(csv_rows(s))),
 ('Заголовки CSV','CSV с заголовками','a,b\n1,2','a\nb',lambda s:'\n'.join(csv_rows(s)[0])),
 ('Добавить номера строк CSV','CSV с заголовками','a\nx','row,a\n1,x',lambda s:(lambda r:csv_text([['row']+r[0]]+[[i]+x for i,x in enumerate(r[1:],1)]))(csv_rows(s))),
 ('CSV → TSV','Прямоугольная CSV','a,b\n1,2','a\tb\n1\t2',lambda s:csv_text(csv_rows(s),'\t')),
 ('Найти пустые ячейки CSV','CSV с заголовками','a,b\n1,','Строка 2, столбец 2',lambda s:'\n'.join(f'Строка {i}, столбец {j}' for i,r in enumerate(csv_rows(s)[1:],2) for j,v in enumerate(r,1) if not v.strip()) or 'Пустых ячеек нет.'),
]:register(g,*args)
g='Кодировки'
for args in [
 ('Кодировать Base64','UTF-8 текст','abc','YWJj',lambda s:base64.b64encode(s.encode()).decode()),
 ('Декодировать Base64','Base64 строка UTF-8','YWJj','abc',lambda s:base64.b64decode(''.join(s.split()),validate=True).decode('utf-8')),
 ('Кодировать HEX','UTF-8 текст','AB','4142',lambda s:s.encode().hex()),
 ('Декодировать HEX','HEX строка UTF-8','4142','AB',lambda s:bytes.fromhex(s).decode('utf-8')),
 ('Кодировать URL','Компонент URL','a b','a%20b',lambda s:urllib.parse.quote(s,safe='')),
 ('Декодировать URL','URL-кодированный компонент','a%20b','a b',lambda s:urllib.parse.unquote(s,errors='strict')),
 ('Экранировать HTML','Любой текст','<x>','&lt;x&gt;',html.escape),
 ('Декодировать HTML entities','HTML entities','&lt;x&gt;','<x>',html.unescape),
 ('Unicode escape JSON','Любой текст','Я','"\\u042f"',lambda s:json.dumps(s,ensure_ascii=True)),
 ('Декодировать JSON-строку','JSON-строка в кавычках','"\\u042f"','Я',lambda s:(lambda v:v if isinstance(v,str) else (_ for _ in ()).throw(ValueError('Нужна строка JSON.')))(jload(s))),
]:register(g,*args)

def nums(s):
    vals=[float(x) for x in re.split(r'[\s,;]+',s.strip()) if x]
    if not 1<=len(vals)<=100000 or any(not math.isfinite(x) or abs(x)>1e100 for x in vals):raise ValueError('Нужны конечные числа (до 100 000), разделённые пробелом/запятой; дроби через точку.')
    return vals

g='Математика · статистика'
for title,expected,fn in [
 ('Сумма','10',sum),('Среднее','2.5',statistics.mean),('Медиана','2.5',statistics.median),('Минимум','1',min),('Максимум','4',max),('Размах','3',lambda a:max(a)-min(a)),('Дисперсия генеральной совокупности','1.25',statistics.pvariance),('Стандартное отклонение','1.11803398875',statistics.pstdev),('Среднее гармоническое','1.92',statistics.harmonic_mean),('Квадратическое среднее','2.73861278753',lambda a:math.sqrt(sum(x*x for x in a)/len(a))),
]:register(g,title,'Числа через пробел, дроби через точку.','1 2 3 4',expected,lambda s,f=fn:scalar(f(nums(s))))

def music_num(s):
    v=float(s)
    if not math.isfinite(v) or not 1<=v<=1000:raise ValueError('Укажи BPM от 1 до 1000.')
    return v

def music_pair(s):
    a=nums(s)
    if len(a)!=2 or not 1<=a[0]<=1000 or not 0<a[1]<=100000:raise ValueError('Укажи BPM и длительность/такты через пробел.')
    return a

def midi_note(s):
    n=int(s)
    if not 0<=n<=127:raise ValueError('MIDI-нота от 0 до 127.')
    return n

def note_midi(s):
    m=re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d{1,2})',s.strip())
    if not m:raise ValueError('Нота вида C4, F#3, Bb2.')
    n=12*(int(m[3])+1)+dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[m[1].upper()]+{'':0,'#':1,'b':-1}[m[2]]
    return str(midi_note(str(n)))
g='Музыка · FL Studio'
for args in [
 ('Длительность четверти в мс','BPM','120','500',lambda s:scalar(60000/music_num(s))),
 ('Delay: восьмая в мс','BPM','120','250',lambda s:scalar(30000/music_num(s))),
 ('Delay: шестнадцатая в мс','BPM','120','125',lambda s:scalar(15000/music_num(s))),
 ('Delay: пунктирная восьмая','BPM','120','375',lambda s:scalar(45000/music_num(s))),
 ('Delay: триольная восьмая','BPM','120','166.666666667',lambda s:scalar(20000/music_num(s))),
 ('Такты → секунды (4/4)','BPM и число тактов','120 8','16',lambda s:(lambda a:scalar(240*a[1]/a[0]))(music_pair(s))),
 ('Секунды → такты (4/4)','BPM и секунды','120 16','8',lambda s:(lambda a:scalar(a[1]*a[0]/240))(music_pair(s))),
 ('MIDI → частота (Гц)','Номер MIDI-ноты','69','440',lambda s:scalar(440*2**((midi_note(s)-69)/12))),
 ('MIDI → название ноты','Номер MIDI-ноты','60','C4',lambda s:(lambda n:['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'][n%12]+str(n//12-1))(midi_note(s))),
 ('Название ноты → MIDI','Нота вида C4, F#3, Bb2','A4','69',note_midi),
]:register(g,*args)

def day(s):return dt.date.fromisoformat(s.strip())
def pair_day(s):
    a=s.split()
    if len(a)!=2:raise ValueError('Две даты ГГГГ-ММ-ДД через пробел.')
    return day(a[0]),day(a[1])
def shift_day(s):
    a=s.split()
    if len(a)!=2:raise ValueError('Дата и число дней через пробел.')
    return (day(a[0])+dt.timedelta(days=int(a[1]))).isoformat()
def age(s):
    a,b=pair_day(s)
    if a>b:raise ValueError('Дата рождения позже даты расчёта.')
    return str(b.year-a.year-((b.month,b.day)<(a.month,a.day)))
g='Дата и время'
for args in [
 ('Разница дат в днях','Две даты через пробел','2026-01-01 2026-01-03','2',lambda s:(lambda a:str((a[1]-a[0]).days))(pair_day(s))),
 ('Прибавить или вычесть дни','Дата и число дней','2026-01-01 3','2026-01-04',shift_day),
 ('День недели','ГГГГ-ММ-ДД','2026-01-01','четверг',lambda s:['понедельник','вторник','среда','четверг','пятница','суббота','воскресенье'][day(s).weekday()]),
 ('Номер недели ISO','ГГГГ-ММ-ДД','2026-01-01','2026-W01',lambda s:(lambda a:f'{a.year}-W{a.week:02d}')(day(s).isocalendar())),
 ('Квартал года','ГГГГ-ММ-ДД','2026-05-01','2',lambda s:str((day(s).month-1)//3+1)),
 ('День года','ГГГГ-ММ-ДД','2026-02-01','32',lambda s:str(day(s).timetuple().tm_yday)),
 ('Дней до конца года','ГГГГ-ММ-ДД','2026-12-30','1',lambda s:(lambda d:str((dt.date(d.year,12,31)-d).days))(day(s))),
 ('Возраст на выбранную дату','Дата рождения и дата расчёта','2000-06-02 2026-06-01','25',age),
 ('Начало недели','ГГГГ-ММ-ДД','2026-01-01','2025-12-29',lambda s:(lambda d:(d-dt.timedelta(days=d.weekday())).isoformat())(day(s))),
 ('Конец недели','ГГГГ-ММ-ДД','2026-01-01','2026-01-04',lambda s:(lambda d:(d+dt.timedelta(days=6-d.weekday())).isoformat())(day(s))),
]:register(g,*args)
g='Контрольные суммы · текст'
# These are distinct algorithms, NOT password hashing or proof of authenticity.
for name,title in [('sha256','SHA-256'),('sha512','SHA-512'),('sha3_256','SHA3-256'),('sha3_512','SHA3-512'),('blake2s','BLAKE2s'),('blake2b','BLAKE2b'),('sha1','SHA-1 (устаревший)'),('md5','MD5 (устаревший)')]:
    register(g,title,'Контрольная сумма UTF-8; не для хранения паролей.','abc',hashlib.new(name,b'abc').hexdigest(),lambda s,n=name:hashlib.new(n,s.encode()).hexdigest())
register(g,'CRC32','Контрольная сумма, не криптографическая.','abc','352441c2',lambda s:f'{zlib.crc32(s.encode()):08x}')
register(g,'Adler-32','Контрольная сумма, не криптографическая.','abc','024d0127',lambda s:f'{zlib.adler32(s.encode()):08x}')
assert len(TOOLS)==100
