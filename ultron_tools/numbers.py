import math
import statistics as st
from collections import Counter
from itertools import accumulate
from .registry import nums, register

def quantile(a, q):
    v = sorted(a)
    pos = (len(v) - 1) * q
    lo = math.floor(pos)
    fraction = pos - lo
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * fraction

def outliers(a):
    lo, hi = (quantile(a, 0.25), quantile(a, 0.75))
    return [x for x in a if x < lo - 1.5 * (hi - lo) or x > hi + 1.5 * (hi - lo)]
ops = [
    ('sum', 'Сумма ряда', math.fsum, 10),
    ('mean', 'Среднее арифметическое', st.mean, 2.5),
    ('median', 'Медиана ряда', st.median, 2.5),
    ('modes', 'Моды ряда', st.multimode, [1, 2, 3, 4]),
    ('min', 'Минимум ряда', min, 1),
    ('max', 'Максимум ряда', max, 4),
    ('span', 'Размах ряда', lambda a: max(a) - min(a), 3),
    ('variance', 'Выборочная дисперсия', st.variance, 5 / 3),
    ('stdev', 'Выборочное стандартное отклонение', st.stdev, math.sqrt(5 / 3)),
    ('rms', 'Среднеквадратичное значение ряда', lambda a: math.sqrt(st.mean((x * x for x in a))), math.sqrt(7.5)),
    ('geomean', 'Среднее геометрическое', st.geometric_mean, 24 ** 0.25),
    ('harmonic', 'Среднее гармоническое', st.harmonic_mean, 1.92),
    ('q1', 'Нижний квартиль', lambda a: quantile(a, 0.25), 1.75),
    ('q3', 'Верхний квартиль', lambda a: quantile(a, 0.75), 3.25),
    ('iqr', 'Межквартильный размах', lambda a: quantile(a, 0.75) - quantile(a, 0.25), 1.5),
    ('mad', 'Медианное абсолютное отклонение', lambda a: median_deviation(a), 1),
    ('diff', 'Разности соседних значений', lambda a: [y - x for x, y in zip(a, a[1:])], [1, 1, 1]),
    ('cumsum', 'Накопительная сумма', lambda a: list(accumulate(a)), [1, 3, 6, 10]),
    ('scale', 'Масштабировать ряд от нуля до единицы', lambda a: scale(a), [0, 1 / 3, 2 / 3, 1]),
    ('outlier', 'Выбросы по правилу Тьюки', outliers, []),
    ('product', 'Произведение ряда', math.prod, 24),
    ('unique', 'Сколько различных чисел', lambda a: len(set(a)), 4),
    ('rank', 'Ранги с усреднением совпадений', lambda a: ranks(a), [1, 2, 3, 4]),
    ('trend', 'Наклон линейного тренда по индексу', lambda a: st.linear_regression(range(len(a)), a).slope, 1),
    ('ma3', 'Скользящее среднее по трём точкам', lambda a: [sum(a[i:i + 3]) / 3 for i in range(len(a) - 2)], [2, 3]),
]

def median_deviation(a):
    midpoint = st.median(a)
    return st.median((abs(x - midpoint) for x in a))

def scale(a):
    low, high = (min(a), max(a))
    return [(v - low) / (high - low) if high != low else 0 for v in a]

def ranks(a):
    counts = Counter(a)
    positions = {}
    offset = 0
    for n in sorted(counts):
        positions[n] = offset + (counts[n] + 1) / 2
        offset += counts[n]
    return [positions[n] for n in a]
register('Статистика', 'stats', 'Числа через пробел. Десятичный разделитель — точка или запятая.', [(k, t, lambda s, f=f: f(nums(s)), '1 2 3 4', e) for k, t, f, e in ops], batch=True)
