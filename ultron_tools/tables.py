import csv, io, json, statistics, math
from collections import Counter, defaultdict
from .registry import register
SAMPLE = 'имя,группа,балл\nА,X,2\nБ,Y,5\nВ,X,3'
HINT = 'Первая строка — JSON-массив параметров. Со второй строки — CSV с заголовком (запятая, точка с запятой или табуляция).'

def table(raw):
    first, body = raw.split('\n', 1)
    args = json.loads(first)
    if not isinstance(args, list):
        raise ValueError('Ожидается список параметров')
    try:
        delimiter = csv.Sniffer().sniff(body[:8192], delimiters=',;\t').delimiter
    except csv.Error:
        delimiter = ','
    data = list(csv.reader(io.StringIO(body, newline=''), delimiter=delimiter, strict=True))
    if not data or not data[0] or len(set(data[0])) != len(data[0]) or ('' in data[0]):
        raise ValueError('Нужны уникальные имена столбцов')
    h, *lines = data
    if any((len(r) != len(h) for r in lines)):
        raise ValueError('Разная ширина строк')
    return (h, [dict(zip(h, r)) for r in lines], args)

def number(s):
    n = float(s.replace(',', '.'))
    if not math.isfinite(n):
        raise ValueError('Требуется конечное число')
    return n

def group_sum(rows, col, value):
    out = defaultdict(float)
    for r in rows:
        out[r[col]] += number(r[value])
    return dict(out)

def pivot(rows, a, b):
    d = defaultdict(Counter)
    for r in rows:
        d[r[a]][r[b]] += 1
    return {k: dict(v) for k, v in d.items()}

def delimited(h, rows, delimiter):
    out = io.StringIO(newline='')
    w = csv.DictWriter(out, h, delimiter=delimiter, lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().rstrip('\n')

def md(h, rows):

    def line(values):
        return '| ' + ' | '.join((str(v).replace('\\', '\\\\').replace('|', '\\|').replace('\n', '<br>') for v in values)) + ' |'
    return '\n'.join([line(h), line(['---'] * len(h)), *(line(r.values()) for r in rows)])

def duplicate(rows, k):
    c = Counter((r[k] for r in rows))
    return {v: n for v, n in c.items() if n > 1}

def take(h, r, n):
    if type(n) != int or n < 0:
        raise ValueError('Нужно неотрицательное целое число строк')
    return r[:n]
a = {'имя': 'А', 'группа': 'X', 'балл': '2'}
b = {'имя': 'Б', 'группа': 'Y', 'балл': '5'}
v = {'имя': 'В', 'группа': 'X', 'балл': '3'}
ops = [
    ('shape', 'Размер CSV в строках и столбцах', lambda h, r: [len(r), len(h)], [], [3, 3]),
    ('headers', 'Названия столбцов CSV', lambda h, r: h, [], list(a)),
    ('column', 'Извлечь столбец CSV', lambda h, r, k: [x[k] for x in r], ['имя'], ['А', 'Б', 'В']),
    ('project', 'Выбрать нужные столбцы CSV', lambda h, r, *keys: [{k: x[k] for k in keys} for x in r], ['имя'], [{'имя': n} for n in 'АБВ']),
    ('equal', 'Отбор строк CSV по точному значению', lambda h, r, k, value: [x for x in r if x[k] == value], ['группа', 'X'], [a, v]),
    ('contains', 'Отбор строк CSV по подстроке', lambda h, r, k, value: [x for x in r if value.casefold() in x[k].casefold()], ['имя', 'б'], [b]),
    ('range', 'Фильтр CSV по числовому диапазону', lambda h, r, k, l, u: [x for x in r if l <= number(x[k]) <= u], ['балл', 2, 3], [a, v]),
    ('sort', 'Сортировка CSV по текстовому столбцу', lambda h, r, k: sorted(r, key=lambda x: x[k].casefold()), ['группа'], [a, v, b]),
    ('numeric', 'Сортировка CSV по числовому столбцу', lambda h, r, k: sorted(r, key=lambda x: number(x[k])), ['балл'], [a, v, b]),
    ('top', 'Строки CSV с максимальным значением', lambda h, r, k: toprows(r, k), ['балл'], [b]),
    ('groups', 'Частоты категорий CSV', lambda h, r, k: dict(Counter((x[k] for x in r))), ['группа'], {'X': 2, 'Y': 1}),
    ('sumgroup', 'Суммы по группам CSV', lambda h, r, k, val: group_sum(r, k, val), ['группа', 'балл'], {'X': 5, 'Y': 5}),
    ('pivot', 'Перекрёстная таблица частот CSV', lambda h, r, k, v: pivot(r, k, v), ['группа', 'балл'], {'X': {'2': 1, '3': 1}, 'Y': {'5': 1}}),
    ('empty', 'Число пустых ячеек в каждом столбце CSV', lambda h, r: {k: sum((not x[k].strip() for x in r)) for k in h}, [], dict.fromkeys(a, 0)),
    ('duplicates', 'Найти повторные ключи CSV', lambda h, r, k: duplicate(r, k), ['группа'], {'X': 2}),
    ('distinct', 'Уникальные значения столбца CSV', lambda h, r, k: list(dict.fromkeys((x[k] for x in r))), ['группа'], ['X', 'Y']),
    ('dedup', 'Оставить первую строку CSV для каждого ключа', lambda h, r, k: dedup(r, k), ['группа'], [a, b]),
    ('sum', 'Сумма числового столбца CSV', lambda h, r, k: math.fsum((number(x[k]) for x in r)), ['балл'], 10),
    ('mean', 'Среднее числового столбца CSV', lambda h, r, k: statistics.mean((number(x[k]) for x in r)), ['балл'], 10 / 3),
    ('transpose', 'Транспонировать таблицу CSV', lambda h, r: list(map(list, zip(h, *(x.values() for x in r)))), [], [['имя', 'А', 'Б', 'В'], ['группа', 'X', 'Y', 'X'], ['балл', '2', '5', '3']]),
    ('markdown', 'CSV в таблицу Markdown', md, [], '| имя | группа | балл |\n| --- | --- | --- |\n| А | X | 2 |\n| Б | Y | 5 |\n| В | X | 3 |'),
    ('tsv', 'Преобразовать CSV в TSV', lambda h, r: delimited(h, r, '\t'), [], SAMPLE.replace(',', '\t')),
    ('head', 'Первые N строк CSV', take, [1], [a]),
    ('fill', 'Заполнить пустые ячейки CSV значением', lambda h, r, k, v: [{**x, k: x[k] if x[k].strip() else v} for x in r], ['балл', '0'], [a, b, v]),
    ('trim', 'Удалить краевые пробелы в ячейках CSV', lambda h, r: [{k: v.strip() for k, v in x.items()} for x in r], [], [a, b, v]),
]

def toprows(r, k):
    high = max((number(x[k]) for x in r), default=None)
    return [x for x in r if number(x[k]) == high]

def dedup(rows, k):
    seen = set()
    out = []
    for x in rows:
        if x[k] not in seen:
            out.append(x)
            seen.add(x[k])
    return out

def wrap(fn):

    def run(s):
        h, r, args = table(s)
        return fn(h, r, *args)
    return run
register('Таблицы CSV', 'csv', HINT, [(k, t, wrap(f), json.dumps(args, ensure_ascii=False) + '\n' + SAMPLE, e) for k, t, f, args, e in ops])
