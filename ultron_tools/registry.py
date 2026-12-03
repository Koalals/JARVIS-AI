"""Shared, deterministic command contract used by the desktop and command line."""
from dataclasses import dataclass
from functools import lru_cache
import json
import math
import re
import csv
import sqlite3
import wave
import unicodedata

@dataclass(frozen=True)
class Tool:
    key: str
    group: str
    title: str
    hint: str
    example: str
    run: object
    expected: object
    batch: bool
TOOLS = {}

def register(group, prefix, hint, rows, *, batch=False):
    for key, title, function, sample, expected in rows:
        ident = prefix + '.' + key
        if ident in TOOLS:
            raise ValueError(ident)
        TOOLS[ident] = Tool(ident, group, title, hint, sample, function, expected, batch)

def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().replace('ё', 'е').split())

@lru_cache(maxsize=1)
def catalog():
    from . import words, numbers, music, geometry, algebra, calendar_tools, formats, tables, colors, sequences, studio, projects
    return tuple(((normalized(f'{t.title} {t.group} {t.key}'), t) for t in TOOLS.values()))

def find(query):
    terms = normalized(query).split()
    return [t for label, t in catalog() if all((word in label for word in terms))]

def identify(name):
    catalog()
    if name in TOOLS:
        return TOOLS[name]
    key = normalized(name)
    for t in TOOLS.values():
        if normalized(t.title) == key:
            return t
    raise ValueError('Инструмент не найден. Открой каталог F4.')

def validate_result(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Результат выходит за диапазон.')
    if isinstance(value, complex):
        raise ValueError('Нужны аргументы с вещественным результатом.')
    if isinstance(value, str):
        value.encode('utf-8')
    elif isinstance(value, (list, tuple)):
        for item in value:
            validate_result(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            validate_result(key)
            validate_result(item)

def execute(tool, raw):
    if not isinstance(raw, str) or len(raw) > 65536:
        raise ValueError('Допустимо до 65 536 символов за один запуск.')
    try:
        result = tool.run(raw)
        validate_result(result)
        return result
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError, OSError, RecursionError, csv.Error, sqlite3.Error, wave.Error, EOFError) as exc:
        raise ValueError(f'{tool.title}. {tool.hint} ({exc})') from None

def display(result):
    if isinstance(result, str):
        return result
    if isinstance(result, float):
        return format(result, '.12g')
    return json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)

def run_batch(tool, raw, cancel=None):
    if not tool.batch:
        raise ValueError('Пакетный режим доступен для первой сотни инструментов.')
    if len(raw) > 262144:
        raise ValueError('Пакет до 256 тысяч символов.')
    jobs = json.loads(raw)
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 100:
        raise ValueError('Нужен JSON-массив из 1–100 строк.')
    report = []
    for i, job in enumerate(jobs, 1):
        if cancel and cancel.is_set():
            report.append({'отменено с позиции': i})
            break
        try:
            report.append({'номер': i, 'результат': execute(tool, job)})
        except ValueError as exc:
            report.append({'номер': i, 'ошибка': str(exc)})
    return report

def nums(raw, count=None):
    values = [float(x.replace(',', '.')) for x in raw.replace(';', ' ').split()]
    if not values or len(values) > 8192 or (not all(map(math.isfinite, values))):
        raise ValueError('Нужен конечный числовой ряд, до 8192 значений.')
    if count is not None and len(values) != count:
        raise ValueError(f'Число аргументов: {count}')
    return values

def apply_n(count, function, *, positive=False):

    def run(raw):
        values = nums(raw, count)
        if positive and min(values) <= 0:
            raise ValueError('Размеры должны быть положительными.')
        return function(*values)
    return run
