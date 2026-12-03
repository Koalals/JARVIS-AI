from math import *
from .registry import register, apply_n

def quadratic(a, b, c):
    if a == 0:
        raise ValueError('Старший коэффициент равен нулю')
    d = b * b - 4 * a * c
    if d < 0:
        return []
    if d == 0:
        return [-b / (2 * a)]
    q = -(b + copysign(sqrt(d), b)) / 2
    return sorted([q / a, c / q])

def logbase(x, b):
    return log(x, b)

def interpolate(x1, y1, x2, y2, x):
    return y1 + (y2 - y1) * (x - x1) / (x2 - x1)
ops = [
    ('linear', 'Корень уравнения ax+b=0', lambda a, b: -b / a, '2 -6', 3),
    ('quadratic', 'Вещественные корни квадратного уравнения', quadratic, '1 -3 2', [1, 2]),
    ('discriminant', 'Дискриминант квадратного уравнения', lambda a, b, c: b * b - 4 * a * c, '1 -3 2', 1),
    ('vertex', 'Вершина параболы по a b c', lambda a, b, c: [-b / (2 * a), c - b * b / (4 * a)], '1 -2 0', [1, -1]),
    ('system', 'Решить систему ax+by=c и dx+ey=f', lambda a, b, c, d, e, f: [(c * e - b * f) / (a * e - b * d), (a * f - c * d) / (a * e - b * d)], '1 1 5 1 -1 1', [3, 2]),
    ('interpolate', 'Линейная интерполяция по двум точкам', interpolate, '0 2 10 12 5', 7),
    ('distance', 'Расстояние между точками на плоскости', lambda x, y, u, v: hypot(x - u, y - v), '0 0 3 4', 5),
    ('middle', 'Середина отрезка', lambda x, y, u, v: [(x + u) / 2, (y + v) / 2], '0 0 4 2', [2, 1]),
    ('dot', 'Скалярное произведение двух 2D-векторов', lambda a, b, c, d: a * c + b * d, '1 2 3 4', 11),
    ('angle', 'Угол между двумя ненулевыми 2D-векторами', lambda a, b, c, d: degrees(acos(max(-1, min(1, (a * c + b * d) / (hypot(a, b) * hypot(c, d)))))), '1 0 0 1', 90),
    ('rotate', 'Повернуть точку на угол в градусах', lambda x, y, d: [x * cos(radians(d)) - y * sin(radians(d)), x * sin(radians(d)) + y * cos(radians(d))], '1 0 90', [0, 1]),
    ('polar', 'Декартовы координаты в полярные', lambda x, y: [hypot(x, y), degrees(atan2(y, x))], '0 2', [2, 90]),
    ('det', 'Определитель матрицы 2×2', lambda a, b, c, d: a * d - b * c, '1 2 3 4', -2),
    ('inverse', 'Обратная матрица 2×2', lambda a, b, c, d: [[d / (a * d - b * c), -b / (a * d - b * c)], [-c / (a * d - b * c), a / (a * d - b * c)]], '1 0 0 2', [[1, 0], [0, 0.5]]),
    ('log', 'Логарифм по заданному основанию', logbase, '8 2', 3),
    ('percent', 'Сколько составляет процент от числа', lambda n, p: n * p / 100, '80 25', 20),
    ('change', 'Процентное изменение от исходного значения', lambda a, b: 100 * (b - a) / abs(a), '80 100', 25),
    ('ratio', 'Разделить число в пропорции a к b', lambda n, a, b: [n * a / (a + b), n * b / (a + b)], '60 1 2', [20, 40]),
    ('weighted', 'Среднее двух значений с весами', lambda x, a, y, b: (x * a + y * b) / (a + b), '10 1 20 3', 17.5),
    ('slope', 'Коэффициент наклона прямой по двум точкам', lambda x, y, u, v: (v - y) / (u - x), '0 1 2 5', 2),
    ('line', 'Значение линейной функции kx+b', lambda k, b, x: k * x + b, '3 1 2', 7),
    ('derivative', 'Производная квадратичной функции в точке', lambda a, b, c, x: 2 * a * x + b, '2 3 1 4', 19),
    ('integral', 'Интеграл линейной функции kx+b на отрезке', lambda k, b, x, y: k * (y * y - x * x) / 2 + b * (y - x), '2 1 0 2', 6),
    ('compound', 'Рост величины по проценту за период', lambda a, p, n: a * (1 + p / 100) ** n, '100 10 2', 121),
    ('decay', 'Остаток после нескольких периодов полураспада', lambda a, t, h: a * 2 ** (-t / h), '80 6 3', 20),
]
register('Алгебра и векторы', 'math', 'Значения через пробел, в порядке из названия или примера.', [(k, t, apply_n(len(s.split()), f), s, e) for k, t, f, s, e in ops])
