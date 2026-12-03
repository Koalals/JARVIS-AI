import math
import re
from .registry import nums, register
NAMES = 'C C# D D# E F F# G G# A A# B'.split()

def note(s):
    m = re.fullmatch('([A-Ga-g])([#b]?)(-?\\d{1,2})', s.strip())
    if not m:
        raise ValueError('Нота с октавой, например C4 или Bb3')
    n = (int(m[3]) + 1) * 12 + NAMES.index(m[1].upper()) + {'': 0, '#': 1, 'b': -1}[m[2]]
    if not 0 <= n <= 127:
        raise ValueError('Диапазон MIDI 0–127')
    return n

def name(n):
    if int(n) != n or not 0 <= n <= 127:
        raise ValueError('Диапазон MIDI 0–127')
    return NAMES[int(n) % 12] + str(int(n) // 12 - 1)

def positive(s, n):
    a = nums(s, n)
    if min(a) <= 0:
        raise ValueError('Введи положительные значения')
    return a

def pitches(s, intervals):
    return [name(note(s) + i) for i in intervals]

def transpose(s):
    n, steps = s.split()
    return name(note(n) + int(steps))

def frequency(s):
    return 440 * 2 ** ((note(s) - 69) / 12)

def add(k, t, fn, example, result):
    return (k, t, fn, example, result)
ops = [
    add('beat', 'Длительность четверти в мс', lambda s: 60000 / positive(s, 1)[0], '120', 500),
    add('tempo', 'Темп BPM по интервалу в мс', lambda s: 60000 / positive(s, 1)[0], '400', 150),
    add('bars', 'Длина фрагмента в секундах по BPM, тактам и долям', lambda s: (lambda bpm, bars, beats: 60 * bars * beats / bpm)(*positive(s, 3)), '140 16 4', 192 / 7),
    add('fit', 'Количество тактов по BPM, секундам и долям', lambda s: (lambda bpm, sec, beats: bpm * sec / (60 * beats))(*positive(s, 3)), '120 60 4', 30),
    add('delay', 'Задержка с точкой в мс по BPM и знаменателю ноты', lambda s: (lambda bpm, den: 360000 / bpm / den)(*positive(s, 2)), '120 8', 375),
    add('triplet', 'Триольная задержка в мс по BPM и знаменателю', lambda s: (lambda bpm, den: 160000 / bpm / den)(*positive(s, 2)), '120 8', 1000 / 6),
    add('sync', 'Частота синхронного LFO по BPM и числу долей', lambda s: (lambda bpm, beats: bpm / 60 / beats)(*positive(s, 2)), '120 4', 0.5),
    add('stretch', 'Коэффициент длительности при смене BPM', lambda s: (lambda orig, target: orig / target)(*positive(s, 2)), '120 150', 0.8),
    add('pitchshift', 'Изменение высоты в полутонах при смене скорости', lambda s: 12 * math.log2(positive(s, 1)[0]), '2', 12),
    add('freq', 'Частота ноты в герцах', frequency, 'A4', 440),
    add('tuner', 'Ближайшая нота для частоты', lambda s: name(round(69 + 12 * math.log2(positive(s, 1)[0] / 440))), '440', 'A4'),
    add('cents', 'Отклонение двух частот в центах', lambda s: (lambda ref, hz: 1200 * math.log2(hz / ref))(*positive(s, 2)), '440 880', 1200),
    add('midi', 'Нота в номер MIDI', note, 'C4', 60),
    add('note', 'Номер MIDI в ноту', lambda s: name(int(s)), '61', 'C#4'),
    add('transpose', 'Транспонировать ноту на полутоны', transpose, 'A3 3', 'C4'),
    add('interval', 'Интервал между нотами в полутонах', lambda s: (lambda a, b: note(b) - note(a))(*s.split()), 'C4 G4', 7),
    add('db', 'Линейное усиление в дБ', lambda s: 20 * math.log10(positive(s, 1)[0]), '1', 0),
    add('gain', 'Децибелы в коэффициент амплитуды', lambda s: 10 ** (nums(s, 1)[0] / 20), '20', 10),
]
for key, title, intervals, result in [
    ('major', 'Построить мажорную гамму', [0, 2, 4, 5, 7, 9, 11, 12], 'C4 D4 E4 F4 G4 A4 B4 C5'),
    ('minor', 'Построить натуральную минорную гамму', [0, 2, 3, 5, 7, 8, 10, 12], 'C4 D4 D#4 F4 G4 G#4 A#4 C5'),
    ('pentatonic', 'Построить минорную пентатонику', [0, 3, 5, 7, 10], 'C4 D#4 F4 G4 A#4'),
    ('triad', 'Построить мажорное трезвучие', [0, 4, 7], 'C4 E4 G4'),
    ('minortriad', 'Построить минорное трезвучие', [0, 3, 7], 'C4 D#4 G4'),
    ('seventh', 'Построить доминантсептаккорд', [0, 4, 7, 10], 'C4 E4 G4 A#4'),
    ('sus4', 'Построить аккорд sus4', [0, 5, 7], 'C4 F4 G4'),
]:
    ops.append(add(key, title, lambda s, iv=intervals: pitches(s, iv), 'C4', result.split()))
register('Музыкальная теория и темп', 'music', 'Введи значения в порядке из названия. Октавы в системе C4 = MIDI 60.', ops, batch=True)
