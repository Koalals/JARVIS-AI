import calendar
from datetime import date, datetime, timedelta
from .registry import register
D = date.fromisoformat
WEEK = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']

def shifted(d, n):
    return (d + timedelta(days=n)).isoformat()

def monthend(d):
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])

def monthshift(d, n):
    year, month = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1])).isoformat()

def workdays(a, b):
    if b < a:
        return -workdays(b, a)
    weeks, rest = divmod((b - a).days, 7)
    return weeks * 5 + sum(((a.weekday() + i) % 7 < 5 for i in range(rest)))

def workshift(d, n):
    if abs(n) > 100000:
        raise ValueError('До 100 000 рабочих дней')
    sign = 1 if n >= 0 else -1
    while n:
        d += timedelta(days=sign)
        if d.weekday() < 5:
            n -= sign
    return d.isoformat()

def clock(s):
    h, m, sec = map(int, s.split(':'))
    if h < 0 or not 0 <= m < 60 or (not 0 <= sec < 60):
        raise ValueError('Часы:минуты:секунды')
    return h * 3600 + m * 60 + sec

def duration(s):
    n = int(s)
    if n < 0:
        raise ValueError('Число секунд должно быть положительным или нулём')
    return f'{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}'

def between(s):
    a, b = s.split()
    return (D(a), D(b))

def shift(s, fn):
    a, n = s.split()
    return fn(D(a), int(n))
ops = [
    ('weekday', 'День недели даты', lambda d: WEEK[d.weekday()], 'среда'),
    ('week', 'Номер недели ISO', lambda d: d.isocalendar()[1], 49),
    ('ordinal', 'Порядковый день года', lambda d: d.timetuple().tm_yday, 336),
    ('quarter', 'Квартал даты', lambda d: (d.month - 1) // 3 + 1, 4),
    ('startweek', 'Начало недели в понедельник', lambda d: shifted(d, -d.weekday()), '2026-11-30'),
    ('endweek', 'Конец недели в воскресенье', lambda d: shifted(d, 6 - d.weekday()), '2026-12-06'),
    ('startmonth', 'Первый день месяца', lambda d: d.replace(day=1).isoformat(), '2026-12-01'),
    ('endmonth', 'Последний день месяца', lambda d: monthend(d).isoformat(), '2026-12-31'),
    ('monthdays', 'Число дней в месяце', lambda d: monthend(d).day, 31),
    ('leap', 'Високосный ли год даты', lambda d: calendar.isleap(d.year), False),
    ('remain', 'Сколько дней до конца года', lambda d: (date(d.year, 12, 31) - d).days, 29),
    ('workmonth', 'Будних дней в месяце без праздников', lambda d: workdays(d.replace(day=1), monthend(d)) + int(monthend(d).weekday() < 5), 23),
    ('nextmon', 'Следующий понедельник после даты', lambda d: shifted(d, 7 - d.weekday()), '2026-12-07'),
    ('quarterstart', 'Начало квартала', lambda d: d.replace(month=(d.month - 1) // 3 * 3 + 1, day=1).isoformat(), '2026-10-01'),
    ('ru', 'Дата в формате ДД.ММ.ГГГГ', lambda d: d.strftime('%d.%m.%Y'), '02.12.2026'),
]
rows = [(k, t, lambda s, f=f: f(D(s.strip())), '2026-12-02', e) for k, t, f, e in ops]
rows.extend([
    ('isodate', 'Российская дата в ISO', lambda s: datetime.strptime(s.strip(), '%d.%m.%Y').date().isoformat(), '02.12.2026', '2026-12-02'),
    ('days', 'Разница между датами в днях', lambda s: (lambda a, b: (b - a).days)(*between(s)), '2026-12-01 2026-12-04', 3),
    ('weekdays', 'Будни в интервале без последней даты и праздников', lambda s: workdays(*between(s)), '2026-12-04 2026-12-08', 2),
    ('add', 'Прибавить календарные дни к дате', lambda s: shift(s, shifted), '2026-12-02 5', '2026-12-07'),
    ('workadd', 'Прибавить рабочие дни без праздников', lambda s: shift(s, workshift), '2026-12-04 1', '2026-12-07'),
    ('months', 'Сдвинуть дату на месяцы', lambda s: shift(s, monthshift), '2024-01-31 1', '2024-02-29'),
    ('seconds', 'Длительность ЧЧ:ММ:СС в секундах', clock, '01:02:03', 3723),
    ('duration', 'Секунды в формат ЧЧ:ММ:СС', duration, '3723', '01:02:03'),
    ('iso_week', 'Дата по году ISO, номеру недели и дню', lambda s: date.fromisocalendar(*map(int, s.split())).isoformat(), '2026 49 3', '2026-12-02'),
    ('gap', 'Разница двух временных меток в секундах', lambda s: (lambda a, b: (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds())(*s.split()), '2026-12-02T10:00 2026-12-02T10:15', 900),
])
register('Календарь и время', 'date', 'Дата в формате ГГГГ-ММ-ДД. Порядок значений показан в примере.', rows)
