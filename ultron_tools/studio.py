"""Read-only inspection of PCM WAV and music production calculations."""
from pathlib import Path
import math, struct, wave
from .registry import register, nums
DEMO = Path(__file__).with_name('click_demo.wav')

def wave_info(raw):
    path = DEMO if raw.strip() == 'демо.wav' else Path(raw.strip().strip('"')).expanduser()
    with wave.open(str(path), 'rb') as f:
        channels, width, rate, n, kind, _ = f.getparams()
        if kind != 'NONE' or rate < 1 or channels < 1 or (width not in (1, 2, 3, 4)):
            raise ValueError('Нужен целочисленный PCM WAV')
        return {'каналы': channels, 'бит': 8 * width, 'Гц': rate, 'кадры': n, 'секунды': n / rate}

def analyze(raw):
    path = DEMO if raw.strip() == 'демо.wav' else Path(raw.strip().strip('"')).expanduser()
    with wave.open(str(path), 'rb') as w:
        ch, width, rate, n, kind, _ = w.getparams()
        if kind != 'NONE' or width not in (1, 2, 3, 4) or n < 1 or (ch < 1) or (rate < 1):
            raise ValueError('Требуется непустой PCM WAV, 8/16/24/32 бита')
        if n * ch > 6000000:
            raise ValueError('Для анализа выбери фрагмент до 6 млн отсчётов по всем каналам')
        limit = 1 << 8 * width - 1
        peak = energy = total = clipped = quiet = cross = 0
        last = 0
        read = 0
        first = None
        final = None
        bychan = [0] * ch
        while (buf := w.readframes(8192)):
            if len(buf) % (width * ch):
                raise ValueError('Повреждён фрейм WAV')
            if width == 3:
                vals = (int.from_bytes(buf[i:i + 3], 'little', signed=True) for i in range(0, len(buf), 3))
            elif width == 1:
                vals = (v - 128 for v in buf)
            else:
                vals = (v[0] for v in struct.iter_unpack('<h' if width == 2 else '<i', buf))
            for i, v in enumerate(vals):
                index = read + i // ch
                channel = i % ch
                av = abs(v)
                peak = max(peak, av)
                energy += v * v
                total += v
                bychan[channel] += v * v
                clipped += v in (-limit, limit - 1)
                quiet += av < limit * 0.001
                if av >= limit * 0.001:
                    if first is None:
                        first = index
                    final = index
                if channel == 0:
                    if v and last and ((v < 0) != (last < 0)):
                        cross += 1
                    if v:
                        last = v
            read += len(buf) // (ch * width)
        if read != n:
            raise ValueError('Неполный WAV')
        count = n * ch
        p = peak / limit
        rms = math.sqrt(energy / count) / limit
        db = lambda x: 20 * math.log10(x) if x else '−∞'
        return {'peak': p, 'rms': rms, 'peak_db': db(p), 'rms_db': db(rms), 'dc': total / count / limit, 'clip': clipped, 'quiet': 100 * quiet / count, 'crest': db(p / rms) if rms else 'тишина', 'cross': cross, 'lead': (first if first is not None else n) / rate, 'tail': (n - 1 - final if final is not None else n) / rate, 'channels': [math.sqrt(v / n) / limit for v in bychan]}

def frames_to_timecode(frames, fps):
    if not frames.is_integer() or not fps.is_integer() or frames < 0 or (fps < 1):
        raise ValueError('Нужны целые кадры и FPS')
    frames, fps = (int(frames), int(fps))
    secs, fr = divmod(frames, fps)
    return f'{secs // 3600:02}:{secs // 60 % 60:02}:{secs % 60:02}:{fr:02}'
info = {'каналы': 1, 'бит': 16, 'Гц': 8000, 'кадры': 8000, 'секунды': 1}
rows = [('info', 'Паспорт PCM WAV', wave_info, 'демо.wav', info)]
for k, title, e in [
    ('peak', 'Пиковая амплитуда WAV', 0.5),
    ('rms', 'Эффективная амплитуда WAV', 0.25),
    ('peak_db', 'Пиковый уровень WAV в dBFS', 20 * math.log10(0.5)),
    ('rms_db', 'Среднеквадратичный уровень WAV в dBFS', 20 * math.log10(0.25)),
    ('dc', 'Постоянное смещение WAV', 0),
    ('clip', 'Отсчёты WAV на пределе PCM', 0),
    ('quiet', 'Доля отсчётов WAV ниже −60 dBFS', 75),
    ('crest', 'Пик-фактор WAV в дБ', 20 * math.log10(2)),
    ('cross', 'Переходы через ноль в первом канале WAV', 1999),
    ('lead', 'Длина тишины в начале WAV', 0.25),
    ('tail', 'Длина тишины в конце WAV', 0.5),
    ('channels', 'Уровень RMS по каналам WAV', [0.25]),
]:
    rows.append((k, title, lambda s, k=k: analyze(s)[k], 'демо.wav', e))
def production_math(key, count, function):
    def run(raw):
        values=nums(raw,count)
        may_be_zero={'pcm':{0},'sample':{0},'frames':{0},'tc':{0},'mp3':{0},'crossfade':{2}}.get(key,set())
        for i,v in enumerate(values):
            if v<0 or (v==0 and i not in may_be_zero):
                raise ValueError('Проверь знак и единицы входных параметров.')
        integer_positions={'pcm':(1,2,3),'rate':(0,1,2),'buffer':(0,1),'fft':(1,), 'midi_tick':(1,), 'crossfade':(0,)}.get(key,())
        if any(not values[i].is_integer() for i in integer_positions):
            raise ValueError('Число каналов, битов или отсчётов должно быть целым.')
        return function(*values)
    return run

for k, t, fn, s, e in [
    ('pcm', 'Размер PCM в байтах по секундам, Гц, битам и каналам', lambda t, r, b, c: math.ceil(t * r) * math.ceil(b / 8) * c, '60 48000 24 2', 17280000),
    ('rate', 'Битрейт PCM в кбит/с по Гц, битам и каналам', lambda r, b, c: r * b * c / 1000, '48000 16 2', 1536),
    ('buffer', 'Задержка аудиобуфера в мс по сэмплам и Гц', lambda n, r: n / r * 1000, '480 48000', 10),
    ('sample', 'Позиция в сэмплах по секундам и частоте', lambda t, r: round(t * r), '2.5 48000', 120000),
    ('nyquist', 'Частота Найквиста по частоте дискретизации', lambda r: r / 2, '44100', 22050),
    ('fft', 'Разрешение FFT по Гц и размеру окна', lambda r, n: r / n, '48000 1024', 46.875),
    ('midi_tick', 'Длина MIDI-тика в мс по BPM и PPQ', lambda bpm, ppq: 60000 / bpm / ppq, '120 480', 500 / 480),
    ('frames', 'Кадры видео по секундам и FPS', lambda t, f: round(t * f), '2.5 24', 60),
    ('tc', 'Таймкод без пропуска кадров по кадру и FPS', frames_to_timecode, '1525 25', '00:01:01:00'),
    ('mp3', 'Оценка размера CBR-файла в МБ по секундам и кбит/с', lambda sec, kbps: sec * kbps / 8000, '100 320', 4),
    ('crossfade', 'Длина плейлиста с одинаковыми кроссфейдами', lambda n, length, overlap: playlist(n, length, overlap), '4 180 5', 705),
    ('loop', 'Коэффициент пересчёта частоты дискретизации', lambda old, new: new / old, '44100 48000', 160 / 147),
]:
    rows.append((k, t, production_math(k, len(s.split()), fn), s, e))

def playlist(n, length, overlap):
    if not n.is_integer() or n < 1 or (not 0 <= overlap <= length):
        raise ValueError('Проверь число треков, длину и перекрытие')
    return n * length - (n - 1) * overlap
register('Аудиофайлы и монтаж', 'studio', 'Для WAV вставь путь к файлу или демо.wav. Для расчёта введи параметры через пробел.', rows)
