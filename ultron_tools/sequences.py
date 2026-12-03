import re
from fractions import Fraction
from math import gcd, lcm, comb, perm, factorial, isqrt, prod
from .registry import register

def integers(s, n, lower=-10 ** 12, upper=10 ** 12):
    a = [int(t) for t in s.split()]
    if len(a) != n or any((v < lower or v > upper for v in a)):
        raise ValueError(f'Нужно {n} целых чисел в диапазоне {lower}…{upper}')
    return a

def fn(f, n, lo=-10 ** 12, hi=10 ** 12):
    return lambda s: f(*integers(s, n, lo, hi))

def factors(n):
    result = []
    k = 2
    while k * k <= n:
        while n % k == 0:
            result.append(k)
            n //= k
        k = 3 if k == 2 else k + 2
    if n > 1:
        result.append(n)
    return result

def divisors(n):
    small = [k for k in range(1, isqrt(n) + 1) if n % k == 0]
    return sorted(set(small + [n // k for k in small]))

def fib(n):
    a, b = (0, 1)
    for _ in range(n):
        a, b = (b, a + b)
    return a

def radix(s):
    num, base = s.split()
    b = int(base)
    if not 2 <= b <= 36:
        raise ValueError('Основание от 2 до 36')
    return int(num, b)

def encode(s):
    n, b = integers(s, 2)
    sign = '-' if n < 0 else ''
    n = abs(n)
    if not 2 <= b <= 36:
        raise ValueError('Основание от 2 до 36')
    digits = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    out = ''
    while n:
        n, k = divmod(n, b)
        out = digits[k] + out
    return sign + (out or '0')

def fraction(s):
    s = s.strip()
    if len(s) > 400 or not re.fullmatch('[+-]?(?:\\d+/\\d+|\\d+(?:\\.\\d*)?|\\.\\d+)', s):
        raise ValueError('Дробь вида 3/7 или 0.25, до 400 символов')
    return Fraction(s)

def small_fraction(s):
    return str(fraction(s))

def fr_op(s, f):
    a, b = s.split()
    return str(f(fraction(a), fraction(b)))
ops = [
    ('gcd', 'Наибольший общий делитель', fn(gcd, 2), '24 18', 6),
    ('lcm', 'Наименьшее общее кратное', fn(lcm, 2), '8 12', 24),
    ('factor', 'Разложение на простые множители', fn(factors, 1, 1, 10 ** 9), '84', [2, 2, 3, 7]),
    ('divisors', 'Все положительные делители', fn(divisors, 1, 1, 10 ** 9), '12', [1, 2, 3, 4, 6, 12]),
    ('prime', 'Проверить простоту числа', fn(lambda n: n > 1 and len(factors(n)) == 1, 1, 0, 10 ** 9), '31', True),
    ('totient', 'Функция Эйлера', fn(lambda n: totient(n), 1, 1, 10 ** 9), '12', 4),
    ('fib', 'Число Фибоначчи с индексом n', fn(fib, 1, 0, 5000), '10', 55),
    ('factorial', 'Факториал целого числа', fn(factorial, 1, 0, 1000), '6', 720),
    ('comb', 'Сочетания из n по k', fn(comb, 2, 0, 1000), '5 2', 10),
    ('perm', 'Размещения из n по k', fn(perm, 2, 0, 1000), '5 2', 20),
    ('catalan', 'Число Каталана', fn(lambda n: comb(2 * n, n) // (n + 1), 1, 0, 1000), '4', 14),
    ('pascal', 'Строка треугольника Паскаля', fn(lambda n: [comb(n, k) for k in range(n + 1)], 1, 0, 120), '4', [1, 4, 6, 4, 1]),
    ('triangular', 'Треугольное число', fn(lambda n: n * (n + 1) // 2, 1, 0), '5', 15),
    ('arith', 'Член арифметической прогрессии по a d n', fn(lambda a, d, n: a + (n - 1) * d, 3), '2 3 4', 11),
    ('arithsum', 'Сумма арифметической прогрессии по a d n', fn(lambda a, d, n: n * (2 * a + (n - 1) * d) // 2, 3), '2 3 4', 26),
    ('modpow', 'Степень целого по модулю', fn(pow, 3, 0, 10 ** 9), '2 10 7', 2),
    ('euclid', 'Частное и остаток целочисленного деления', fn(lambda a, b: list(divmod(a, b)), 2), '17 5', [3, 2]),
    ('base', 'Записать число в системе с основанием 2–36', encode, '31 16', '1F'),
    ('decimal', 'Прочитать число из системы с основанием 2–36', radix, '1F 16', 31),
    ('fraction', 'Сократить обыкновенную дробь', small_fraction, '42/56', '3/4'),
    ('fadd', 'Сложить две точные дроби', lambda s: fr_op(s, lambda a, b: a + b), '1/3 1/6', '1/2'),
    ('fmul', 'Перемножить две точные дроби', lambda s: fr_op(s, lambda a, b: a * b), '2/3 3/7', '2/7'),
    ('mixed', 'Представить дробь как целую и остаточную части', lambda s: (lambda f: [int(f), str(f - int(f))])(fraction(s)), '7/3', [2, '1/3']),
    ('digits', 'Сумма цифр целого числа', fn(lambda n: sum(map(int, str(abs(n)))), 1), '2026', 10),
    ('bits', 'Число единичных битов в неотрицательном целом', fn(int.bit_count, 1, 0), '13', 3),
]

def totient(n):
    for p in set(factors(n)):
        n -= n // p
    return n
register('Целые числа и дроби', 'seq', 'Целые числа через пробел. Дроби в виде 2/3.', ops)
