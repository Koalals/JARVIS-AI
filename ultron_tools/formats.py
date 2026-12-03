import base64, binascii, csv, hashlib, html, io, json, re
from urllib.parse import quote, unquote, urlsplit, parse_qsl
from html.parser import HTMLParser
from .registry import register

class ExtractText(HTMLParser):

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

def plaintext(s):
    p = ExtractText()
    p.feed(s)
    p.close()
    return ' '.join((v.strip() for v in p.parts if v.strip()))

def shape(s):
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError('Нужен JSON-объект')
    return data

def flatten(value, prefix=''):
    if isinstance(value, (dict, list)) and value:
        items = value.items() if isinstance(value, dict) else enumerate(value)
        out = {}
        for k, v in items:
            token = str(k).replace('~', '~0').replace('/', '~1')
            out.update(flatten(v, prefix + '/' + token))
        return out
    return {prefix: value}

def to_csv(s):
    rows = json.loads(s)
    if not isinstance(rows, list) or not all((isinstance(r, dict) for r in rows)):
        raise ValueError('Массив JSON-объектов')
    keys = list(dict.fromkeys((k for r in rows for k in r)))
    stream = io.StringIO(newline='')
    w = csv.DictWriter(stream, keys, lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return stream.getvalue().rstrip('\n')

def csv_json(s):
    reader = csv.DictReader(io.StringIO(s))
    return list(reader)

def unescape_json(s):
    v = json.loads(s)
    if not isinstance(v, str):
        raise ValueError('Ожидается строка JSON в кавычках')
    return v

def url_parts(s):
    u = urlsplit(s.strip())
    return {'схема': u.scheme, 'узел': u.hostname, 'путь': u.path, 'запрос': u.query, 'фрагмент': u.fragment}
ops = [
    ('pretty', 'Форматировать JSON с отступами', lambda s: json.dumps(json.loads(s), ensure_ascii=False, indent=2), '{"a":1}', '{\n  "a": 1\n}'),
    ('compact', 'Уплотнить JSON', lambda s: json.dumps(json.loads(s), ensure_ascii=False, separators=(',', ':')), '[ 1, 2 ]', '[1,2]'),
    ('keys', 'Список верхних ключей JSON', lambda s: list(shape(s)), '{"b":2,"a":1}', ['b', 'a']),
    ('flat', 'Развернуть JSON в пути JSON Pointer', lambda s: flatten(json.loads(s)), '{"a":[2]}', {'/a/0': 2}),
    ('ndjson', 'JSON-массив в NDJSON', lambda s: to_ndjson(s), '[1,2]', '1\n2'),
    ('readnd', 'Прочитать строки NDJSON в массив', lambda s: [json.loads(x) for x in s.splitlines() if x.strip()], '1\n2', [1, 2]),
    ('tocsv', 'Массив JSON-объектов в CSV', to_csv, '[{"имя":"Бас"}]', 'имя\nБас'),
    ('fromcsv', 'CSV с заголовком в JSON', csv_json, 'n,x\nA,2', [{'n': 'A', 'x': '2'}]),
    ('quote', 'Экранировать текст как строку JSON', lambda s: json.dumps(s, ensure_ascii=False), 'a"b', '"a\\"b"'),
    ('unquote', 'Раскодировать строку JSON', unescape_json, '"a\\nb"', 'a\nb'),
    ('b64', 'Текст в Base64', lambda s: base64.b64encode(s.encode()).decode(), 'бас', '0LHQsNGB'),
    ('unb64', 'Прочитать UTF-8 из Base64', lambda s: base64.b64decode(s.strip(), validate=True).decode(), '0LHQsNGB', 'бас'),
    ('hex', 'Текст UTF-8 в hex', lambda s: s.encode().hex(), 'А', 'd090'),
    ('unhex', 'Прочитать текст UTF-8 из hex', lambda s: bytes.fromhex(s).decode(), 'd090', 'А'),
    ('urlencode', 'Закодировать компонент URL', lambda s: quote(s, safe=''), 'a/b c', 'a%2Fb%20c'),
    ('urldecode', 'Декодировать компонент URL', lambda s: unquote(s, errors='strict'), 'a%2Fb%20c', 'a/b c'),
    ('urlparts', 'Разобрать адрес на компоненты', url_parts, 'https://example.org/a?b=1#c', {'схема': 'https', 'узел': 'example.org', 'путь': '/a', 'запрос': 'b=1', 'фрагмент': 'c'}),
    ('query', 'Параметры строки запроса', lambda s: [list(p) for p in parse_qsl(s.lstrip('?'), keep_blank_values=True)], 'a=b+c&d=', [['a', 'b c'], ['d', '']]),
    ('escape', 'Экранировать HTML', html.escape, '<b>', '&lt;b&gt;'),
    ('entities', 'Раскодировать HTML-сущности', html.unescape, '&amp;', '&'),
    ('htmltext', 'Извлечь текст из HTML', plaintext, '<b>Бит</b>', 'Бит'),
    ('sha', 'Контрольная сумма SHA-256 текста', lambda s: hashlib.sha256(s.encode()).hexdigest(), 'abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'),
    ('crc', 'Контрольная сумма CRC32 текста', lambda s: f'{binascii.crc32(s.encode()):08x}', '123456789', 'cbf43926'),
    ('points', 'Коды символов Unicode', lambda s: [f'U+{ord(c):04X}' for c in s], 'Я!', ['U+042F', 'U+0021']),
    ('frompoints', 'Собрать строку из кодов Unicode', lambda s: ''.join((chr(int(t.upper().removeprefix('U+'), 16)) for t in s.split())), 'U+042F U+0021', 'Я!'),
]

def to_ndjson(s):
    a = json.loads(s)
    if not isinstance(a, list):
        raise ValueError('Нужен JSON-массив')
    return '\n'.join((json.dumps(v, ensure_ascii=False) for v in a))
register('Форматы данных', 'data', 'Вставь исходные данные в формате примера.', ops)
