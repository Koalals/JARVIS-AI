import re
import unicodedata
from collections import Counter
from .registry import register

def words(s):
    return re.findall("[^\\W_]+(?:[-’'][^\\W_]+)*", s, re.UNICODE)

def unique(items):
    return list(dict.fromkeys(items))

def freq(s):
    return dict(Counter((w.casefold() for w in words(s))).most_common())
register('Текст и списки', 'text', 'Введи текст. Для операций со строками вставь несколько строк.', [
    ('word_count', 'Посчитать слова', lambda s: len(words(s)), 'Бит и бас', 3),
    ('chars', 'Длина текста в символах', len, 'Ёж!', 3),
    ('bytes', 'Размер текста в UTF-8', lambda s: len(s.encode()), 'Ёж', 4),
    ('frequency', 'Частотный словарь', freq, 'Бас бит бас', {'бас': 2, 'бит': 1}),
    ('vocabulary', 'Словарь уникальных слов', lambda s: sorted(set((w.casefold() for w in words(s)))), 'Бит бас бит', ['бас', 'бит']),
    ('longest', 'Самое длинное слово', lambda s: max(words(s), key=len, default=''), 'ритм музыка', 'музыка'),
    ('sentences', 'Разбить на предложения', lambda s: [x.strip() for x in re.split('(?<=[.!?…])\\s+', s.strip()) if x], 'Бит готов. Слушай!', ['Бит готов.', 'Слушай!']),
    ('paragraphs', 'Подсчитать абзацы', lambda s: len([p for p in re.split('\\n\\s*\\n', s.strip()) if p]), 'А\n\nБ', 2),
    ('dedup', 'Убрать повторяющиеся строки', lambda s: '\n'.join(unique(s.splitlines())), 'бас\nбит\nбас', 'бас\nбит'),
    ('sort', 'Отсортировать строки по алфавиту', lambda s: '\n'.join(sorted(s.splitlines(), key=str.casefold)), 'Бит\nбас', 'бас\nБит'),
    ('reverse', 'Перевернуть порядок строк', lambda s: '\n'.join(reversed(s.splitlines())), 'куплет\nприпев', 'припев\nкуплет'),
    ('number', 'Пронумеровать строки', lambda s: '\n'.join((f'{i}. {v}' for i, v in enumerate(s.splitlines(), 1))), 'Бас\nБит', '1. Бас\n2. Бит'),
    ('trim', 'Убрать краевые пробелы строк', lambda s: '\n'.join((x.strip() for x in s.splitlines())), ' А \n Б', 'А\nБ'),
    ('flat', 'Свести пробельные символы к пробелу', lambda s: ' '.join(s.split()), ' Бит  и\nбас ', 'Бит и бас'),
    ('blank', 'Удалить пустые строки', lambda s: '\n'.join((x for x in s.splitlines() if x.strip())), 'а\n \nб', 'а\nб'),
    ('slug', 'Создать метку для ссылки', lambda s: re.sub('[^\\w]+', '-', s.casefold()).strip('-'), 'Бит № 5', 'бит-5'),
    ('initials', 'Получить инициалы', lambda s: ''.join((x[0].upper() + '.' for x in words(s))), 'Иван Петров', 'И.П.'),
    ('checklist', 'Сделать Markdown-чеклист', lambda s: '\n'.join(('- [ ] ' + x.strip() for x in s.splitlines() if x.strip())), 'бас\nбит', '- [ ] бас\n- [ ] бит'),
    ('quotes', 'Оформить текст как Markdown-цитату', lambda s: '\n'.join(('> ' + x for x in s.splitlines())), 'Готово', '> Готово'),
    ('hashtags', 'Извлечь хештеги', lambda s: unique(re.findall('(?<!\\w)#(\\w+)', s)), 'Релиз #музыка #бит', ['музыка', 'бит']),
    ('links', 'Извлечь веб-ссылки из текста', lambda s: unique((x.rstrip('.,!?') for x in re.findall('https?://[^\\s<>\\"]+', s))), 'См. https://example.org.', ['https://example.org']),
    ('numbers', 'Извлечь числа из текста', lambda s: re.findall('[-+]?\\d+(?:[.,]\\d+)?', s), 'BPM 140, длина 2.5 мин', ['140', '2.5']),
    ('ngrams', 'Частоты пар соседних слов', lambda s: dict(Counter((a + ' ' + b for a, b in zip(words(s.casefold()), words(s.casefold())[1:])))), 'бас бит бас', {'бас бит': 1, 'бит бас': 1}),
    ('normalize', 'Нормализовать составные символы Unicode', lambda s: unicodedata.normalize('NFC', s), 'ё', 'ё'),
    ('overlap', 'Общие слова двух строк', lambda s: sorted(set(words(s.split('\n', 1)[0].casefold())) & set(words(s.split('\n', 1)[1].casefold()))), 'бит бас\nбит кик', ['бит']),
], batch=True)
