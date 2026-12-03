import colorsys, math
from .registry import register, nums

def rgb(s):
    s = s.strip().lstrip('#')
    s = ''.join((c * 2 for c in s)) if len(s) == 3 else s
    if len(s) != 6:
        raise ValueError('HEX из трёх или шести цифр')
    return tuple(bytes.fromhex(s))

def hx(vals):
    return '#' + ''.join((f'{math.floor(x + 0.5000000001):02X}' for x in vals))

def tohex(s):
    c = nums(s, 3)
    if not all((x.is_integer() and 0 <= x <= 255 for x in c)):
        raise ValueError('Каналы RGB от 0 до 255')
    return hx(c)

def unit(s):
    return [v / 255 for v in rgb(s)]

def hl(s):
    return colorsys.rgb_to_hls(*unit(s))

def color(h, l, s):
    return hx((255 * v for v in colorsys.hls_to_rgb(h % 1, l, s)))

def rot(s, angle):
    h, l, sat = hl(s)
    return color(h + angle / 360, l, sat)

def two(s):
    a, b = s.split()
    return (rgb(a), rgb(b))

def mix(a, b, x):
    return hx(((1 - x) * v + x * w for v, w in zip(a, b)))

def linear(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

def lum(s):
    return sum((c * linear(v) for c, v in zip((0.2126, 0.7152, 0.0722), unit(s))))

def contrast(s):
    a, b = sorted((lum(v) for v in s.split()))
    return (b + 0.05) / (a + 0.05)

def hslhex(s):
    h, sat, l = nums(s, 3)
    if not (0 <= sat <= 100 and 0 <= l <= 100):
        raise ValueError('S и L от 0 до 100')
    return color(h / 360, l / 100, sat / 100)

def gradient(s):
    a, b, n = s.split()
    n = int(n)
    if not 2 <= n <= 256:
        raise ValueError('От 2 до 256 цветов')
    return [mix(rgb(a), rgb(b), i / (n - 1)) for i in range(n)]

def cmyk(s):
    r, g, b = unit(s)
    v = max(r, g, b)
    return [(v - c) / v * 100 if v else 0 for c in (r, g, b)] + [(1 - v) * 100]

def from_cmyk(s):
    c, m, y, k = nums(s, 4)
    if any((not 0 <= x <= 100 for x in (c, m, y, k))):
        raise ValueError('Проценты от 0 до 100')
    return hx((255 * (1 - v / 100) * (1 - k / 100) for v in (c, m, y)))

def hsvhex(s):
    h, sat, v = nums(s, 3)
    if not (0 <= sat <= 100 and 0 <= v <= 100):
        raise ValueError('S и V от 0 до 100')
    return hx((x * 255 for x in colorsys.hsv_to_rgb(h % 360 / 360, sat / 100, v / 100)))

def weighted(s):
    a, b, p = s.split()
    p = float(p)
    if not 0 <= p <= 100:
        raise ValueError('Процент от 0 до 100')
    return mix(rgb(a), rgb(b), p / 100)
ops = [
    ('rgb', 'HEX в каналы RGB', lambda s: list(rgb(s)), '#F80', [255, 136, 0]),
    ('hex', 'Каналы RGB в HEX', tohex, '255 136 0', '#FF8800'),
    ('hsl', 'HEX в HSL', lambda s: (lambda h, l, v: [h * 360, v * 100, l * 100])(*hl(s)), '#FF0000', [0, 100, 50]),
    ('fromhsl', 'HSL в HEX', hslhex, '120 100 50', '#00FF00'),
    ('hsv', 'HEX в HSV', lambda s: (lambda h, v, b: [h * 360, v * 100, b * 100])(*colorsys.rgb_to_hsv(*unit(s))), '#00FF00', [120, 100, 100]),
    ('fromhsv', 'HSV в HEX', hsvhex, '240 100 100', '#0000FF'),
    ('cmyk', 'HEX в расчётный CMYK', cmyk, '#FF0000', [0, 100, 100, 0]),
    ('fromcmyk', 'Расчётный CMYK в HEX', from_cmyk, '0 100 100 0', '#FF0000'),
    ('invert', 'Инвертировать RGB-каналы', lambda s: hx((255 - v for v in rgb(s))), '#FF8800', '#0077FF'),
    ('gray', 'Оттенок серого по весам Rec. 709', lambda s: hx([sum((c * v for c, v in zip((0.2126, 0.7152, 0.0722), rgb(s))))] * 3), '#FF0000', '#363636'),
    ('lum', 'Относительная яркость sRGB', lum, '#FFFFFF', 1),
    ('contrast', 'Коэффициент контраста двух цветов', contrast, '#000 #FFF', 21),
    ('ink', 'Выбрать чёрный или белый текст по контрасту', lambda s: '#000000' if contrast(s + ' #000') >= contrast(s + ' #FFF') else '#FFFFFF', '#111', '#FFFFFF'),
    ('weight', 'Смешать два RGB-цвета по проценту второго', weighted, '#000 #FFF 50', '#808080'),
    ('gradient', 'Построить градиент из N образцов', gradient, '#000 #FFF 3', ['#000000', '#808080', '#FFFFFF']),
    ('complement', 'Дополнительный цвет по цветовому кругу', lambda s: rot(s, 180), '#F00', '#00FFFF'),
    ('triad', 'Триадная палитра', lambda s: [rot(s, a) for a in (0, 120, 240)], '#F00', ['#FF0000', '#00FF00', '#0000FF']),
    ('analog', 'Аналоговая палитра ±30°', lambda s: [rot(s, a) for a in (-30, 0, 30)], '#F00', ['#FF0080', '#FF0000', '#FF8000']),
    ('square', 'Квадратная цветовая палитра', lambda s: [rot(s, a) for a in (0, 90, 180, 270)], '#F00', ['#FF0000', '#80FF00', '#00FFFF', '#8000FF']),
    ('split', 'Раздельно-дополнительная палитра', lambda s: [rot(s, a) for a in (0, 150, 210)], '#F00', ['#FF0000', '#00FF80', '#0080FF']),
    ('distance', 'Расстояние цветов в пространстве RGB', lambda s: math.dist(*two(s)), '#000000 #030400', 5),
    ('565', 'Упаковать RGB в RGB565', lambda s: (lambda r, g, b: f'{r >> 3 << 11 | g >> 2 << 5 | b >> 3:04X}')(*rgb(s)), '#F00', 'F800'),
    ('un565', 'Развернуть RGB565 в HEX', lambda s: unpack(s), 'F800', '#FF0000'),
    ('css', 'Нотация CSS rgb()', lambda s: 'rgb(' + ', '.join(map(str, rgb(s))) + ')', '#ABC', 'rgb(170, 187, 204)'),
    ('swatch', 'Сформировать CSS-переменные палитры', lambda s: '\n'.join((f'--color-{i}: {hx(rgb(v))};' for i, v in enumerate(s.split(), 1))), '#F00 #0F0', '--color-1: #FF0000;\n--color-2: #00FF00;'),
]

def unpack(s):
    n = int(s, 16)
    if not 0 <= n <= 65535:
        raise ValueError('Требуется 16-битный код')
    return hx([(n >> 11 & 31) * 255 / 31, (n >> 5 & 63) * 255 / 63, (n & 31) * 255 / 31])
register('Цвет и дизайн', 'color', 'HEX с решёткой или числовые компоненты через пробел. Для палитры введи базовый цвет.', ops)
