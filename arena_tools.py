"""Read-only local tools. No shell, subprocess, network or arbitrary code execution."""
from __future__ import annotations
import math,os,sys,platform,shutil,struct,statistics,collections,zipfile,hashlib,wave,threading,datetime,csv,io,re,json
from pathlib import Path
from arena_dota import Tool,integer,num,check
TOOLS=[]
def tool(title,group,description,fields=()):
    def decorate(fn):
        TOOLS.append(Tool('G%02d'%(len(TOOLS)+1),title,group,description,fields,fn));return fn
    return decorate
FILE=('path','Путь к файлу',''); DIR=('path','Путь к папке',''); BPM=('bpm','BPM','140'); NOTES=('notes','Ноты MIDI через пробел','60 64 67'); TEXT=('text','Текст / данные',''); ROOT=Path(__file__).resolve().parent

def path(p,key='path',directory=False):
    raw=p.get(key,'').strip().strip('"')
    if not raw:raise ValueError('Укажи путь.')
    x=Path(raw).expanduser().resolve()
    if not (x.is_dir() if directory else x.is_file()):raise ValueError('Папка или файл не найдены.')
    return x

def bounded_read(p,max_bytes=8*1024*1024):
    with p.open('rb') as f:b=f.read(max_bytes+1)
    if len(b)>max_bytes:raise ValueError('Превышен допустимый размер файла.')
    return b

def scan(p,cancel,max_files=10000):
    base=path(p,directory=True); count=0; truncated=False; out=[];errors=[];dirs=0
    for folder,sub,files in os.walk(base,followlinks=False,onerror=lambda e:errors.append(str(e)) if len(errors)<5 else None):
        check(cancel);dirs+=1
        if dirs>10000:truncated=True;break
        sub[:]=[d for d in sub if not (Path(folder)/d).is_symlink() and not getattr(Path(folder)/d,'is_junction',lambda:False)()]
        for name in files:
            check(cancel);count+=1
            if count>max_files:truncated=True;break
            q=Path(folder)/name
            try:
                if q.is_symlink() or not q.is_file():continue
                st=q.stat();out.append((q,st.st_size,st.st_mtime))
            except OSError as e:
                if len(errors)<5:errors.append(str(e))
        if truncated:break
    return base,out,truncated,errors

def digest(q,cancel):
    before=q.stat();h=hashlib.sha256()
    with q.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):check(cancel);h.update(b)
    after=q.stat()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Файл изменился при чтении.')
    return h.hexdigest()

def bpm(p):return num(p['bpm'],20,400)
def note_list(p,key='notes'):
    a=[integer(x,0,127) for x in p[key].split()]
    if not 1<=len(a)<=1024:raise ValueError('Введи 1–1024 MIDI-ноты.')
    return a

def db(v):return round(20*math.log10(v),2) if v>0 else None

def wav_info(q,analyze=False,cancel=None):
    with wave.open(str(q),'rb') as w:
        frames=w.getnframes();rate=w.getframerate();nch=w.getnchannels();width=w.getsampwidth();out={'channels':nch,'sample_rate':rate,'bits_per_sample':width*8,'frames':frames,'seconds':round(frames/rate,6)}
        if not analyze:return out
        if width not in (1,2,3,4) or nch>16:raise ValueError('Поддерживается целочисленный PCM WAV до 16 каналов.')
        if frames*nch*width>64*1024*1024:raise ValueError('Для анализа уровня выбери WAV до 64 МБ PCM.')
        peak=total=clipped=0;sq=0.0;count=0;scale=2**(8*width-1)
        while True:
            check(cancel);b=w.readframes(8192)
            if not b:break
            for i in range(0,len(b),width):
                v=(b[i]-128) if width==1 else int.from_bytes(b[i:i+width],'little',signed=True);peak=max(peak,abs(v));sq+=v*v;count+=1;clipped+=int(v in (-scale,scale-1))
        out.update({'peak_dbfs':db(peak/scale),'rms_dbfs':db(math.sqrt(sq/count)/scale) if count else None,'full_scale_samples':clipped,'samples_read':count});return out

def midi_header(q):
    with q.open('rb') as f:
        b=f.read(14)
        if len(b)!=14 or b[:4]!=b'MThd' or int.from_bytes(b[4:8],'big')!=6:raise ValueError('Не найден стандартный MIDI-заголовок MThd.')
        fmt,n,division=struct.unpack('>HHH',b[8:14]);
        if fmt not in (0,1,2) or not n or not division:raise ValueError('Некорректный MIDI-заголовок.')
        tracks=[]
        for i in range(n):
            h=f.read(8)
            if len(h)!=8 or h[:4]!=b'MTrk':raise ValueError('Не найден MTrk.')
            size=int.from_bytes(h[4:],'big');f.seek(size,1)
            if f.tell()>q.stat().st_size:raise ValueError('MIDI-дорожка обрезана.')
            tracks.append(size)
        return {'format':fmt,'tracks':n,'ticks_per_quarter':division if not division&32768 else None,'smpte_division':division if division&32768 else None,'track_bytes':tracks[:100],'truncated_track_list':len(tracks)>100}

@tool('Проверка WAV: формат и длина','Музыка','Проверка заголовка PCM WAV. Float WAV может требовать преобразования ACE SPEED.',(FILE,))
def wav(p,c):return wav_info(path(p))
@tool('Пиковая и RMS громкость WAV','Музыка','Уровень PCM, число отсчётов на полной шкале. Не измеряет LUFS.',(FILE,))
def levels(p,c):return wav_info(path(p),True,c)
@tool('Проверка структуры MIDI','Музыка','Проверяет заголовок и размеры MIDI-дорожек; не воспроизводит музыку.',(FILE,))
def midi(p,c):return midi_header(path(p))
@tool('Проверка заголовка FLP','Музыка','Проверка FLhd и FLdt и границ данных; не гарантия открытия FL Studio.',(FILE,))
def flp(p,c):
    q=path(p);size=q.stat().st_size
    with q.open('rb') as f:
        b=f.read(22)
        if len(b)<22 or b[:4]!=b'FLhd' or int.from_bytes(b[4:8],'little')!=6 or b[14:18]!=b'FLdt':raise ValueError('Не найден стандартный заголовок FLP.')
        fmt,channels,ppq=struct.unpack('<HHH',b[8:14]);length=int.from_bytes(b[18:22],'little')
        if length>size-22 or not ppq:raise ValueError('Некорректный или обрезанный FLP.')
        return {'format':fmt,'channels':channels,'ppq':ppq,'data_bytes':length,'file_bytes':size,'note':'Только структурная проверка.'}
@tool('Инвентаризация Drum Kit','Музыка','Количество файлов по аудиоформатам и суммарный размер, до 10 000 файлов.',(DIR,))
def kits(p,c):
    b,rs,tr,e=scan(p,c);a=[r for r in rs if r[0].suffix.lower() in ('.wav','.flac','.mp3','.aif','.aiff','.ogg')];return {'counts':dict(collections.Counter(r[0].suffix.lower() for r in a)),'total_bytes':sum(r[1] for r in a),'truncated':tr,'errors':e}
@tool('Темп аудиолупа из длительности','Музыка','Расчёт BPM, если известны точная длительность и число тактов (4/4).',(('seconds','Секунды','13.7142857'),('bars','Число тактов','8')))
def loop_bpm(p,c):return {'bpm':round(240*num(p['bars'],.125,10000)/num(p['seconds'],.001,100000),3)}
@tool('Транспонирование MIDI-нот','Музыка','Сдвиг последовательности нот на полутона, без выхода за диапазон MIDI.',(NOTES,('semitones','Полутона (со знаком)','-2')))
def transpose(p,c):
    shift=int(p['semitones']);a=[n+shift for n in note_list(p)]
    if any(n<0 or n>127 for n in a):raise ValueError('Ноты выходят за диапазон MIDI.')
    return a
@tool('Построение аккорда','Музыка','Ноты аккорда по MIDI-основе и типу: major/minor/dim/aug/maj7/min7/dom7.',(('root','Тоника MIDI','60'),('quality','Тип аккорда','minor')))
def chord(p,c):
    intervals={'major':[0,4,7],'minor':[0,3,7],'dim':[0,3,6],'aug':[0,4,8],'maj7':[0,4,7,11],'min7':[0,3,7,10],'dom7':[0,4,7,10]};root=integer(p['root'],0,127);q=p['quality'].strip().lower()
    if q not in intervals:raise ValueError('Неизвестный тип аккорда.')
    a=[root+x for x in intervals[q]]
    if max(a)>127:raise ValueError('Выход за диапазон MIDI.')
    return a
@tool('Проверка нот в тональности','Музыка','Выявление нот вне мажорной или натуральной минорной гаммы.',(NOTES,('root','Тоника MIDI','60'),('mode','major/minor','minor')))
def scale(p,c):
    root=integer(p['root'],0,127);mode=p['mode'].strip().lower();iv={'major':{0,2,4,5,7,9,11},'minor':{0,2,3,5,7,8,10}}
    if mode not in iv:raise ValueError('Выбери major или minor.')
    a=note_list(p);return {'outside':[n for n in a if (n-root)%12 not in iv[mode]],'count':len(a)}
@tool('Сдвиг питча и коэффициент скорости','Музыка','Коэффициент resampling для заданного количества полутонов.',(('semitones','Полутона','3'),))
def pitch(p,c):return {'ratio':round(2**(num(p['semitones'],-48,48)/12),7)}
@tool('Коэффициент gain по децибелам','Музыка','Перевод изменения усиления в линейный множитель амплитуды.',(('db','Усиление, дБ','-6'),))
def gain(p,c):return {'amplitude_multiplier':round(10**(num(p['db'],-100,100)/20),8)}
@tool('Headroom до целевого пика','Музыка','Сколько дБ добавить/убрать от измеренного пика. Не нормализует файл.',(('peak','Текущий пик dBFS','-1'),('target','Целевой пик dBFS','-6')))
def headroom(p,c):return {'gain_db':round(num(p['target'],-100,0)-num(p['peak'],-100,0),3)}
@tool('Размер несжатого WAV','Музыка','Приблизительный объём PCM без заголовков, для планирования диска.',(('seconds','Длительность','120'),('rate','Частота Hz','48000'),('bits','Битность','24'),('channels','Каналы','2')))
def wav_size(p,c):
    n=round(num(p['seconds'],0,86400)*integer(p['rate'],8000,384000))*integer(p['channels'],1,32);bits=integer(p['bits'],8,32)
    if bits not in (8,16,24,32):raise ValueError('Битность: 8/16/24/32.')
    b=n*bits//8;return {'bytes':b,'MiB':round(b/1024**2,3)}
@tool('Расчёт буфера и задержки','Музыка','Теоретическая задержка одного буфера, не измеряет полную ASIO-задержку.',(('samples','Отсчёты буфера','256'),('rate','Частота Hz','48000')))
def latency(p,c):return {'one_buffer_ms':round(1000*integer(p['samples'],1,1000000)/integer(p['rate'],8000,384000),3)}
@tool('План аранжировки с таймкодами','Музыка','Разметка секций трека в 4/4: название:такты через запятую.',(BPM,('sections','Секции','Intro:8, Hook:16, Verse:16, Hook:16, Outro:8')))
def arrangement(p,c):
    t=0;out=[]
    for x in p['sections'].split(',')[:100]:
        title,n=x.rsplit(':',1);bars=integer(n,1,1000);out.append({'section':title.strip(),'start_bar':t+1,'bars':bars,'start_sec':round(t*240/bpm(p),3),'end_sec':round((t+bars)*240/bpm(p),3)});t+=bars
    return out
@tool('Топ больших файлов','Файлы','Только чтение; ограниченный рекурсивный обход без перехода по ссылкам.',(DIR,('limit','Количество (1–100)','20')))
def largest(p,c):
    b,rs,tr,e=scan(p,c);return {'files':[{'name':str(q.relative_to(b)),'bytes':n} for q,n,_ in sorted(rs,key=lambda r:r[1],reverse=True)[:integer(p['limit'],1,100)]],'truncated':tr,'errors':e}
@tool('Сводка по расширениям','Файлы','Количество и байты по расширению внутри выбранной папки.',(DIR,))
def extensions(p,c):
    b,rs,tr,e=scan(p,c);d={}
    for q,n,t in rs:
        x=d.setdefault(q.suffix.lower() or '(нет)',[0,0]);x[0]+=1;x[1]+=n
    return {'extensions':dict(sorted(d.items(),key=lambda x:x[1][1],reverse=True)),'truncated':tr,'errors':e}
@tool('Проверка двух файлов на идентичность','Файлы','Сравнение размера и SHA-256; лимит 512 МБ на файл.',(FILE,('other','Путь ко второму файлу','')))
def identical(p,c):
    a=path(p);b=path(p,'other');sa=a.stat().st_size;sb=b.stat().st_size
    if max(sa,sb)>512*1024**2:raise ValueError('Лимит 512 МБ на файл.')
    return {'same_bytes':sa==sb and digest(a,c)==digest(b,c),'bytes_a':sa,'bytes_b':sb}
@tool('Инвентаризация ZIP','Файлы','Читает только список ZIP, ничего не распаковывает.',(FILE,))
def zip_inventory(p,c):
    q=path(p)
    if q.stat().st_size>512*1024**2:raise ValueError('ZIP превышает 512 МБ.')
    with zipfile.ZipFile(q) as z:
        a=z.infolist();return {'entries':len(a),'uncompressed_bytes':sum(x.file_size for x in a),'compressed_bytes':sum(x.compress_size for x in a),'first_100':[x.filename for x in a[:100]]}
@tool('Поиск опасных путей внутри ZIP','Файлы','Проверка абсолютных путей, .. и ссылок в архиве без распаковки.',(FILE,))
def zip_safety(p,c):
    q=path(p)
    if q.stat().st_size>512*1024**2:raise ValueError('ZIP превышает 512 МБ.')
    with zipfile.ZipFile(q) as z:
        out=[]
        for a in z.infolist():
            check(c);s=a.filename.replace('\\','/');
            if s.startswith('/') or ':' in s or '..' in s.split('/') or (a.external_attr>>16)&0o170000==0o120000:out.append(a.filename)
        return {'suspicious_count':len(out),'examples':out[:100],'note':'Не является проверкой на вредоносный код.'}
@tool('План переименования файлов','Файлы','Предпросмотр добавления префикса, включая обнаружение конфликтов. Без записи.',(DIR,('prefix','Префикс','beat_')))
def rename(p,c):
    b=path(p,directory=True);prefix=p['prefix']
    if not prefix or len(prefix)>40 or re.search(r'[<>:"/\\|?*\x00-\x1f]',prefix):raise ValueError('Недопустимый префикс.')
    out=[]
    for q in b.iterdir():
        check(c)
        if q.is_symlink() or not q.is_file():continue
        n=q.with_name(prefix+q.name);out.append({'old':q.name,'new':n.name,'collision':n.exists()})
        if len(out)==500:break
    return {'preview_only':True,'rows':out,'limit':500}
@tool('Недавно изменённые файлы','Файлы','Список файлов за выбранное число дней в указанной папке.',(DIR,('days','Дней','7'),('limit','Количество','20')))
def recent_files(p,c):
    b,rs,tr,e=scan(p,c);end=datetime.datetime.now().timestamp()-86400*num(p['days'],.01,3650);a=sorted((r for r in rs if r[2]>=end),key=lambda r:r[2],reverse=True)[:integer(p['limit'],1,100)];return {'files':[{'name':str(q.relative_to(b)),'modified':datetime.datetime.fromtimestamp(t).isoformat(timespec='seconds')} for q,n,t in a],'truncated':tr,'errors':e}
@tool('Проверка UTF-8 файла','Файлы','Проверяет декодирование и BOM; не изменяет файл.',(FILE,))
def utf8(p,c):
    b=bounded_read(path(p));s=b.decode('utf-8-sig');return {'valid_utf8':True,'bom':b.startswith(b'\xef\xbb\xbf'),'characters':len(s),'nul_present':'\0' in s}
@tool('Свободное место на выбранном диске','Система','Объём и процент свободного места для указанной папки.',(DIR,))
def disk(p,c):
    d=shutil.disk_usage(path(p,directory=True));return {'total_GiB':round(d.total/1024**3,2),'free_GiB':round(d.free/1024**3,2),'used_pct':round(100*d.used/d.total,2)}
@tool('Проверка виртуальных окружений ULTRON','Система','Проверка наличия интерпретаторов; ничего не запускает.',())
def envs(p,c):
    return {name:any((ROOT/name/x).is_file() for x in ('Scripts/python.exe','bin/python')) for name in ('.venv','.ultron_venv','.live_voice_venv','jarvis_compact_data/venv')}
@tool('Проверка файлов голосовых моделей','Система','Поиск файлов голосовых моделей только в известных каталогах.',())
def voice_files(p,c):
    out={}
    for name in ('ultron_models','jarvis_compact_data','live_voice_models'):
        q=ROOT/name;out[name]={'exists':q.is_dir()}
        if q.is_dir():
            try:
                b,rs,tr,e=scan({'path':str(q)},c,2000);out[name].update({'onnx_or_model_files':sum(x[0].suffix.lower() in ('.onnx','.bin','.safetensors','.gguf') for x in rs),'truncated':tr})
            except OSError:pass
    return out
@tool('Проверка наличия Git и FFmpeg','Система','Ищет программы в PATH. Не запускает установку.',())
def binaries(p,c):return {x:bool(shutil.which(x)) for x in ('git','ffmpeg','ffprobe','ollama','fl64')}
@tool('Сведения об интерпретаторе','Система','Версия Python и архитектура текущего процесса.',())
def python_info(p,c):return {'python':sys.version.split()[0],'bits':struct.calcsize('P')*8,'os':platform.system(),'machine':platform.machine(),'logical_cpus':os.cpu_count()}
@tool('Проверка столбца CSV','Данные','Пропуски, уникальные значения и среднее числовых значений.',(TEXT,('column','Имя столбца','score')))
def csv_profile(p,c):
    r=csv.DictReader(io.StringIO(p['text']));col=p['column']
    if not r.fieldnames or col not in r.fieldnames or len(set(r.fieldnames))!=len(r.fieldnames):raise ValueError('Нет уникального заголовка указанного столбца.')
    a=[]
    for row in r:
        check(c)
        if None in row or row.get(col) is None:raise ValueError('Непрямоугольная таблица.')
        a.append(row[col])
    v=[]
    for x in a:
        try:y=float(x)
        except ValueError:continue
        if math.isfinite(y):v.append(y)
    return {'rows':len(a),'missing':sum(not x.strip() for x in a),'unique_nonempty':len({x for x in a if x.strip()}),'numeric_count':len(v),'numeric_mean':round(statistics.mean(v),4) if v else None}
@tool('Сравнение списков без учёта порядка','Данные','Сравнивает уникальные непустые строки двух списков.',(('left','Первый список (строки)','A\nB'),('right','Второй список (строки)','B\nC')))
def listdiff(p,c):
    a={x.strip() for x in p['left'].splitlines() if x.strip()};b={x.strip() for x in p['right'].splitlines() if x.strip()};return {'only_left':sorted(a-b),'only_right':sorted(b-a),'common':sorted(a&b)}
assert len(TOOLS)==30

def execute(t,p,cancel=None):
    check(cancel);out=t.run(p,cancel);check(cancel);return {'source':'Локально • без сетевого запроса','action':t.title,'result':out}
