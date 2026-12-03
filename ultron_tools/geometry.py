from math import pi, sqrt, hypot, radians, ceil
from .registry import register, apply_n

def heron(a, b, c):
    p = (a + b + c) / 2
    if p <= max(a, b, c):
        raise ValueError('Стороны не образуют треугольник')
    return sqrt(p * (p - a) * (p - b) * (p - c))
ops = [
    ('rect', 'Площадь прямоугольника', lambda a, b: a * b, '10 8', 80),
    ('perimeter', 'Периметр прямоугольника', lambda a, b: 2 * (a + b), '10 8', 36),
    ('diagonal', 'Диагональ прямоугольника', hypot, '3 4', 5),
    ('triangle', 'Площадь треугольника по основанию и высоте', lambda b, h: b * h / 2, '4 3', 6),
    ('heron', 'Площадь треугольника по трём сторонам', heron, '3 4 5', 6),
    ('circle', 'Площадь круга по радиусу', lambda r: pi * r * r, '2', 4 * pi),
    ('circumference', 'Длина окружности по радиусу', lambda r: 2 * pi * r, '3', 6 * pi),
    ('arc', 'Длина дуги по радиусу и углу в градусах', lambda r, d: r * radians(d), '2 90', pi),
    ('sector', 'Площадь кругового сектора по радиусу и углу', lambda r, d: r * r * radians(d) / 2, '2 90', pi),
    ('ellipse', 'Площадь эллипса по полуосям', lambda a, b: pi * a * b, '2 3', 6 * pi),
    ('trapezoid', 'Площадь трапеции по основаниям и высоте', lambda a, b, h: (a + b) * h / 2, '2 4 3', 9),
    ('rhombus', 'Площадь ромба по диагоналям', lambda a, b: a * b / 2, '6 4', 12),
    ('box', 'Объём прямоугольного помещения', lambda a, b, h: a * b * h, '10 8 3', 240),
    ('walls', 'Площадь стен прямоугольной комнаты', lambda a, b, h: 2 * (a + b) * h, '10 8 3', 108),
    ('sphere', 'Объём шара', lambda r: 4 * pi * r ** 3 / 3, '3', 36 * pi),
    ('ball', 'Площадь поверхности шара', lambda r: 4 * pi * r * r, '2', 16 * pi),
    ('cylinder', 'Объём цилиндра', lambda r, h: pi * r * r * h, '2 3', 12 * pi),
    ('cone', 'Объём конуса', lambda r, h: pi * r * r * h / 3, '2 3', 4 * pi),
    ('pyramid', 'Объём пирамиды по площади основания и высоте', lambda a, h: a * h / 3, '12 3', 12),
    ('cylside', 'Боковая поверхность цилиндра', lambda r, h: 2 * pi * r * h, '2 3', 12 * pi),
    ('slope', 'Уклон в процентах по подъёму и горизонтали', lambda h, d: 100 * h / d, '1 20', 5),
    ('drawing', 'Размер на чертеже в мм по метрам и масштабу 1 к N', lambda m, n: 1000 * m / n, '10 100', 100),
    ('real', 'Размер в метрах по миллиметрам чертежа и масштабу', lambda mm, n: mm * n / 1000, '80 100', 8),
    ('tiles', 'Число плиток по площади и размерам плитки в метрах', lambda area, w, h: max(1, ceil(round(area / (w * h), 12))), '12 0.5 0.5', 48),
    ('paint', 'Объём краски по площади, слоям и укрывистости м²/л', lambda a, n, k: a * n / k, '30 2 10', 6),
]
register('Геометрия и чертежи', 'geo', 'Положительные размеры в одинаковых единицах, в порядке из названия.', [(k, t, apply_n(len(s.split()), f, positive=True), s, e) for k, t, f, s, e in ops], batch=True)
