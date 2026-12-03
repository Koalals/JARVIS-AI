"""Direct Windows Yandex Music controls. No LLM, browser or account tokens."""
from __future__ import annotations
import asyncio
import logging
import ntpath
import os
from pathlib import Path
import re
import time
from collections import Counter

PREFERRED = (5, 129, 0)
ACTION = 'yandex_music_local'
NAME = 'Яндекс Музыка'
NAMES = r'(?:яндекс\s*музык[ауие]|яндекс\s*мьюзик|yandex\s*music)'
VERSION = r'(?:\s+v?\d+(?:[.\s]\d+){0,4})?'
APP = rf'{NAMES}{VERSION}'
EXE_STEMS = {'яндексмузыка', 'yandexmusic', 'yandexmusicdesktop'}


def norm(value):
    return ' '.join(re.findall(r'[^\W_]+', str(value).casefold().replace('ё','е')))


def packed(value):
    return norm(value).replace(' ', '')


def app_version(name):
    """None = unrelated; () = unversioned; tuple = versioned."""
    m = re.fullmatch(rf'({NAMES}){VERSION}', str(name).strip().casefold().replace('ё','е'))
    if not m:
        return None
    return tuple(int(n) for n in re.findall(r'\d+', m.string[m.end(1):]))


def pathkey(path):
    return ntpath.normcase(ntpath.normpath(str(path)))


def rank(row):
    ver = app_version(row.get('name','')) or ()
    kind = row.get('kind')
    ext = ntpath.splitext(row.get('target',''))[1].casefold()
    return (ver == PREFERRED, bool(ver), ver, kind == 'file' and ext == '.exe', kind == 'file')


def candidates(rows, check=None):
    if check is None:
        check = lambda row: row.get('kind') != 'file' or os.name != 'nt' or Path(row['target']).is_file()
    found = [row for row in rows if app_version(row.get('name','')) is not None
             and row.get('kind') in {'file','appid'} and row.get('target')
             and (row['kind'] != 'file' or ntpath.splitext(row['target'])[1].casefold() in {'.exe','.lnk'})
             and check(row)]
    return sorted(found, key=rank, reverse=True)


def dedup_catalog(rows):
    """Never mutate the underlying catalog; prefer the selected desktop version."""
    choices = candidates(rows)
    if not choices:
        return rows
    primary = choices[0]
    out = []
    inserted = False
    for row in rows:
        if app_version(row.get('name','')) is not None:
            if not inserted:
                out.append(primary)
                inserted = True
        else:
            out.append(row)
    return out


# Absolute app volume, spoken Russian numbers, no change to system master.
NUM_SMALL={n:i for i,n in enumerate('ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split())}
NUM_SMALL.update({'нуль':0,'одна':1,'одно':1,'две':2})
NUM_TENS={n:i*10 for i,n in enumerate('двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split(),2)}


def parse_volume(value):
    value=norm(value)
    value=re.sub(r'\s+(?:процент|процента|процентов)$','',value).strip()
    if re.fullmatch(r'\d{1,3}',value):
        n=int(value)
        return n if 0<=n<=100 else None
    if value in ('сто','сотня','максимум','полную','полную громкость'):
        return 100
    if value in ('наполовину','половину','половина'):
        return 50
    if value in NUM_SMALL:
        return NUM_SMALL[value]
    parts=value.split()
    if len(parts)==1:
        return NUM_TENS.get(parts[0])
    if len(parts)==2 and parts[0] in NUM_TENS and 1<=NUM_SMALL.get(parts[1],-1)<=9:
        return NUM_TENS[parts[0]]+NUM_SMALL[parts[1]]
    return None


def route_volume(text):
    # Explicit music-only grammar: "громкость компьютера" is not a music command.
    c=norm(text)
    m=re.fullmatch(r'(?:(?:поставь|установи|выставь|сделай|измени|поменяй|задай)\s+)?громкость\s+(?:музыки|яндекс\s*музыки)(?:\s+на|\s+до)?(?:\s+(.+))?',c)
    if not m:
        m=re.fullmatch(r'(?:поставь|сделай|установи)\s+(?:музыку|яндекс\s*музыку)\s+(?:на\s+)?(.+)',c)
        if not m or not re.match(r'^(?:\d|нол|нул|один|одна|дв[ае]|три|четыр|пят|шест|сем|восем|дев|деся|одиннад|двенад|сто|полов|наполов|максим)',m.group(1)):
            return None
    n=None if re.search(r'(?<!\w)[-−]\s*\d',text) else parse_volume(m.group(1) or '')
    if n is None:
        return 'Назови громкость музыки от нуля до ста процентов.',None
    return '',(ACTION,('volume',n))


def matching_audio_sessions(sessions, expected=''):
    found=[]
    for s in sessions:
        try:
            p=s.Process
            if not p:
                continue
            exe=p.exe()
            if not exe or not is_music_exe(exe):
                continue
            if expected and pathkey(exe)!=pathkey(expected):
                continue
            found.append((s,pathkey(exe)))
        except Exception:
            continue
    if not expected and len({path for _,path in found})!=1:
        return []
    return [s for s,_ in found]


def apply_volume(sessions, percent):
    if not isinstance(percent,int) or isinstance(percent,bool) or not 0<=percent<=100:
        raise ValueError('volume outside 0..100')
    applied=0
    for session in sessions:
        try:
            v=session.SimpleAudioVolume
            v.SetMasterVolume(percent/100.0,None)
            if percent>0 and v.GetMute():
                v.SetMute(0,None)
            if abs(v.GetMasterVolume()-percent/100.0)<=.012 and (percent==0 or not v.GetMute()):
                applied+=1
        except Exception:
            logging.debug('Cannot set Yandex Music audio session',exc_info=True)
    return applied


def set_music_volume(row,percent):
    try:
        import comtypes
        comtypes.CoInitialize()
        try:
            from pycaw.pycaw import AudioUtilities
            expected=preferred_exe(row)
            # Some catalogs expose only an AppID or shortcut. The selected
            # verified native window can disambiguate the executable path.
            if not expected:
                matches=windows(row)
                paths={pathkey(w[2]):w[2] for w in matches}
                if len(paths)==1:
                    expected=next(iter(paths.values()))
            sessions=matching_audio_sessions(AudioUtilities.GetAllSessions(),expected)
            if not sessions:
                return 'Не нашёл аудиосессию Яндекс Музыки. Сначала включи трек, затем задай громкость.'
            applied=apply_volume(sessions,percent)
            if applied==len(sessions):
                return f'Громкость Яндекс Музыки: {percent} процентов.'
            if applied:
                return 'Громкость изменилась не во всех аудиосессиях Яндекс Музыки.'
            return 'Не удалось изменить громкость Яндекс Музыки.'
        finally:
            comtypes.CoUninitialize()
    except ImportError:
        return 'Не установлена библиотека управления громкостью. Повтори установку обновления.'
    except Exception:
        logging.exception('Yandex Music volume failed')
        return 'Не удалось изменить громкость Яндекс Музыки. Подробности в журнале.'


def route(raw):
    # Keep punctuation in titles (except terminal punctuation) and version numbers.
    text = re.sub(r'^(?:эй[ ,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,.!?:;–—-]*', '', raw.strip(), flags=re.I)
    text = re.sub(r'^(?:пожалуйста|будь добр)[\s,]+', '', text, flags=re.I)
    text = re.sub(r'[\s,]+пожалуйста[.!?]*$', '', text, flags=re.I)
    text = ' '.join(text.rstrip(' !?.,').split())
    low = text.casefold().replace('ё','е')
    volume=route_volume(text)
    if volume is not None:
        return volume
    def result(op, arg=''):
        return '', (ACTION, (op,arg))
    # Explicit website commands and unrelated applications retain their old routes.
    if re.fullmatch(rf'(?:открой|открои|открыть|откройте|запусти|запустить|покажи)\s+(?:(?:мне|приложение|программу)\s+)*{APP}', low):
        return result('open')
    if re.fullmatch(rf'(?:закрой|закрыть|закройте|выключи|заверши)\s+(?:(?:мне|приложение|программу|окно)\s+)*{APP}', low):
        return result('close')
    if re.fullmatch(r'(?:поставь|включи|сделай)\s+(?:(?:музыку\s+)?на\s+)?паузу(?:\s+(?:музыки|музыку|в музыке))?|(?:останови|выключи|приостанови)\s+(?:музыку|воспроизведение)', low):
        return result('pause')
    if re.fullmatch(r'(?:включи|поставь)\s+(?:следующий трек|следующую песню)', low):
        return result('next')
    if re.fullmatch(r'(?:включи|поставь)\s+(?:предыдущий трек|предыдущую песню)', low):
        return result('previous')
    if re.fullmatch(r'(?:следующий|следующую|переключи|переключай|скипни|пропусти)\s+(?:трек|песню|музыку|композицию)|следующая песня|следующий трек|дальше музыку', low):
        return result('next')
    if re.fullmatch(r'(?:предыдущий|предыдущую|прошлый|прошлую)\s+(?:трек|песню|композицию)|предыдущая песня|верни предыдущий трек', low):
        return result('previous')
    if re.fullmatch(r'(?:что (?:сейчас )?играет|какая (?:сейчас )?(?:играет песня|песня играет)|назови (?:песню|трек)|какой сейчас трек)', low):
        return result('now')
    # Recognize explicit suffixes but do not route unrelated "включи ..." phrases.
    clean = re.sub(rf'\s+(?:в|из|на)\s+{APP}$','', text, flags=re.I)
    scoped = clean != text
    c = clean.casefold().replace('ё','е')
    if re.fullmatch(r'(?:включи|запусти|поставь|играй)\s+(?:мою волну|моя волна)', c):
        return result('wave')
    if re.fullmatch(r'(?:включи|запусти|поставь|продолжи|возобнови)\s+(?:мне\s+)?(?:музыку|музыка|воспроизведение)', c) or re.fullmatch(rf'(?:включи|запусти)\s+{APP}', c):
        return result('play')
    if scoped and re.fullmatch(r'(?:пауза|поставь на паузу|поставь паузу|останови музыку|останови воспроизведение)', c):
        return result('pause')
    if scoped and c in ('следующий трек','следующая песня','переключи трек'):
        return result('next')
    if scoped and c in ('предыдущий трек','предыдущая песня'):
        return result('previous')
    if re.fullmatch(r'(?:включи|поставь|сыграй|найди|запусти)\s+(?:мне\s+)?(?:песню|песня|трек|композицию)', c):
        return 'Назови трек, например: включи трек Кино Кукушка.', None
    m = re.fullmatch(r'(?:включи|поставь|сыграй|найди|запусти)\s+(?:мне\s+)?(?:песню|песня|трек|композицию|музыку)\s+(.+)', clean, re.I)
    if not m and scoped:
        m = re.fullmatch(r'(?:включи|поставь|сыграй|найди)\s+(.+)', clean, re.I)
    if m:
        query = m.group(1).strip(' «»\"')
        if not query or len(query)>160 or any(ord(c)<32 for c in query):
            return 'Назови одну песню или исполнителя.', None
        return result('search' if c.startswith('найди ') else 'track', query)
    return None


def is_music_exe(path):
    return packed(ntpath.splitext(ntpath.basename(path))[0]) in EXE_STEMS


def resolve_shortcut(path):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        return win32com.client.Dispatch('WScript.Shell').CreateShortcut(path).TargetPath
    except Exception:
        return ''
    finally:
        pythoncom.CoUninitialize()


def primary(catalog):
    rows = catalog.entries() if catalog else []
    selected = candidates(rows)
    if selected:
        return selected[0]
    for base, rel in [('LOCALAPPDATA','Programs/YandexMusic'),('ProgramFiles','YandexMusic'),('ProgramFiles(x86)','YandexMusic')]:
        if not os.environ.get(base):
            continue
        for name in ('Яндекс Музыка.exe','YandexMusic.exe'):
            path = Path(os.environ[base]) / rel / name
            if path.is_file():
                return {'name':NAME,'kind':'file','target':str(path)}
    return None


def preferred_exe(row):
    if not row or row['kind'] != 'file':
        return ''
    target = row['target']
    if ntpath.splitext(target)[1].casefold() == '.lnk':
        target = resolve_shortcut(target)
    return target if target and is_music_exe(target) else ''


def select_windows(rows, exe=''):
    """Rows: hwnd, pid, verified executable path. Prefer exact selected install."""
    known = [x for x in rows if is_music_exe(x[2])]
    if exe:
        return [x for x in known if pathkey(x[2]) == pathkey(exe)]
    if len({pathkey(x[2]) for x in known}) == 1:
        return known
    return []


def windows(row):
    import win32api, win32con, win32gui, win32process
    out=[]
    def collect(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd,win32con.GW_OWNER):
                return True
            if not win32gui.GetWindowText(hwnd).strip():
                return True
            _,pid = win32process.GetWindowThreadProcessId(hwnd)
            handle = win32api.OpenProcess(0x1000, False, pid)
            try:
                # QueryFullProcessImageName is in win32process on recent pywin32;
                # ctypes fallback works with the same limited-access handle.
                import ctypes
                from ctypes import wintypes
                fn = ctypes.WinDLL('kernel32', use_last_error=True).QueryFullProcessImageNameW
                fn.argtypes = [wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
                fn.restype = wintypes.BOOL
                buf = ctypes.create_unicode_buffer(32768)
                size = wintypes.DWORD(len(buf))
                if fn(int(handle),0,buf,ctypes.byref(size)):
                    out.append((hwnd,pid,buf.value))
            finally:
                handle.Close()
        except Exception:
            pass
        return True
    win32gui.EnumWindows(collect,None)
    return select_windows(out,preferred_exe(row))


def launch(row):
    if not row:
        return False
    if row['kind'] == 'file':
        if not Path(row['target']).is_file():
            return False
        os.startfile(row['target'])
    elif row['kind'] == 'appid':
        os.startfile('shell:AppsFolder\\' + row['target'])
    else:
        return False
    return True


def wait_window(row, seconds=14):
    current=windows(row)
    if not current:
        if not launch(row):
            return None
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            time.sleep(.5)
            current=windows(row)
            if current:
                break
    return current[0] if current else None


def session_match(source, row=None):
    # Only known native-player identity; never an active browser session.
    source = str(source).strip()
    if is_music_exe(source):
        expected = preferred_exe(row)
        return not expected or not ntpath.isabs(source) or pathkey(source) == pathkey(expected)
    if packed(source) in {'yandexmusic','comyandexmusic','ruyandexmusic','яндексмузыка','yandexmusicdesktop'}:
        return True
    if row and row.get('kind') == 'appid' and source.casefold() == row['target'].casefold():
        return True
    # Electron or packaged app IDs with explicit music identifiers.
    if re.fullmatch(r'(?:Yandex(?:\.|_)?Music(?:Desktop)?|com\.yandex\.music|ru\.yandex\.music)(?:_[a-z0-9]+)?(?:![a-z0-9.]+)?',source,re.I):
        return True
    return False


async def media_async(op,row):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    mgr = await Manager.request_async()
    sessions=[s for s in mgr.get_sessions() if session_match(s.source_app_user_model_id,row)]
    if len(sessions)!=1:
        return None
    s=sessions[0]
    if op=='now':
        props=await s.try_get_media_properties_async()
        title=props.title or ''
        return (f'Сейчас: {title}' + (f' — {props.artist}.' if props.artist else '.')) if title else None
    method={'play':'try_play_async','pause':'try_pause_async','next':'try_skip_next_async','previous':'try_skip_previous_async'}[op]
    return bool(await getattr(s,method)())


def media(op,row):
    try:
        return asyncio.run(asyncio.wait_for(media_async(op,row), timeout=6))
    except Exception:
        logging.debug('Yandex Music media session unavailable',exc_info=True)
        return None


def label(control):
    try:
        return control.element_info.name or ''
    except Exception:
        return ''


def control_type(control):
    try:
        return control.element_info.control_type
    except Exception:
        return ''


def nodes(root, kind=None):
    try:
        return root.descendants(control_type=kind) if kind else root.descendants()
    except Exception:
        return []


def visible(control):
    try:
        return control.is_visible() and control.is_enabled()
    except Exception:
        return False


def distinct(controls):
    result=[]; seen=set()
    for c in controls:
        try:
            identity=tuple(c.element_info.runtime_id) or id(c)
        except Exception:
            identity=id(c)
        if identity not in seen:
            seen.add(identity); result.append(c)
    return result


def matching(root, names, kinds=('Button',)):
    wanted={norm(n) for n in names}
    return distinct([c for kind in kinds for c in nodes(root,kind) if visible(c) and norm(label(c)) in wanted])


def invoke(control, hwnd):
    try:
        # InvokePattern directly on the selected UIA element, no global keystrokes.
        control.iface_invoke.Invoke()
        return True
    except Exception:
        try:
            import win32gui
            if win32gui.GetAncestor(win32gui.GetForegroundWindow(),2) != hwnd:
                return False
            if not visible(control):
                return False
            control.click_input()
            return True
        except Exception:
            return False


PLAY = ('Воспроизвести','Воспроизведение','Кнопка воспроизведения','Слушать','Играть','Play','Продолжить','Продолжить воспроизведение')
PAUSE = ('Пауза','Приостановить','Pause','Поставить на паузу')
CONTROLS={'play':PLAY,'pause':PAUSE,'next':('Следующий трек','Следующая песня','Следующий','Next track','Next'), 'previous':('Предыдущий трек','Предыдущая песня','Предыдущий','Previous track','Previous')}


def activate_window(hwnd):
    import win32gui, win32con
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd,win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


def open_ui(window):
    from pywinauto import Desktop
    hwnd=window[0]
    activate_window(hwnd)
    return Desktop(backend='uia').window(handle=hwnd).wrapper_object()


# UI Automation helpers for the first visible search track, not a global play button.
SEARCH_NAMES = ('Поиск','Искать','Найти','Поиск музыки','Поиск треков','Search','Что будем искать?','Поиск в Яндекс Музыке','Трек, альбом, исполнитель','Найти трек, альбом, исполнителя','Треки, альбомы, исполнители','Поиск по музыке')
TRACK_NAMES = {'треки','песни','tracks','songs','найденные треки','все треки','all tracks','результаты по трекам'}
OTHER_SECTIONS = {'исполнители','альбомы','плейлисты','подкасты','аудиокниги','клипы','artists','albums','playlists','podcasts','audiobooks','videos','история поиска','недавние запросы','недавно искали','recent searches'}


def automation_id(control):
    try:
        return str(control.element_info.automation_id or '')
    except Exception:
        return ''


def rect(control):
    try:
        r=control.rectangle()
        if r.right>r.left and r.bottom>r.top:
            return (r.left,r.top,r.right,r.bottom)
    except Exception:
        pass
    return None


def foreground(hwnd):
    try:
        import win32gui
        return win32gui.GetAncestor(win32gui.GetForegroundWindow(),2)==hwnd
    except Exception:
        return False


def focused(field):
    try:
        return bool(field.element_info.element.CurrentHasKeyboardFocus)
    except Exception:
        try:
            return bool(field.has_keyboard_focus())
        except Exception:
            return False


def search_fields(root, after_navigation=False):
    edits=[c for c in nodes(root,'Edit') if visible(c)]
    named=[]
    for c in edits:
        key=norm(label(c)); aid=norm(automation_id(c))
        if key in {norm(n) for n in SEARCH_NAMES} or 'поиск' in key or 'search' in key or 'search' in aid or 'поиск' in aid:
            named.append(c)
    if named:
        return distinct(named)
    # The one unnamed edit is safe only immediately after opening the search view.
    if after_navigation and len(edits)==1:
        return edits
    return []


def get_search_field(root,hwnd):
    found=search_fields(root)
    if len(found)==1:
        return found[0]
    buttons=matching(root,SEARCH_NAMES,('Button','Hyperlink','TabItem','ListItem','Text'))
    # Prefer actionable controls over nested text with an identical name.
    buttons=[b for b in buttons if control_type(b)!='Text'] or buttons
    if buttons and invoke(buttons[0],hwnd):
        for _ in range(12):
            time.sleep(.3)
            found=search_fields(root,True)
            if len(found)==1:
                return found[0]
    return None


def field_value(field):
    try:
        return str(field.get_value())
    except Exception:
        try:
            return str(field.iface_value.CurrentValue)
        except Exception:
            return None


def input_query(field,hwnd,query):
    # Real keyboard events trigger Electron's onInput handler. Never send keys to
    # any other window, or to a different element in the same window.
    try:
        from pywinauto.keyboard import send_keys
        field.set_focus()
        if foreground(hwnd) and focused(field):
            safe=''.join('{' + c + '}' if c in '+^%~(){}' else c for c in query)
            send_keys('^a' + safe,with_spaces=True,vk_packet=True,pause=.015)
            value=field_value(field)
            if value is None or norm(value)==norm(query):
                return True
    except Exception:
        pass
    # ValuePattern fallback does not generate input outside the identified edit.
    try:
        field.set_edit_text(query)
        value=field_value(field)
        return value is not None and norm(value)==norm(query)
    except Exception:
        return False


def put_query(root,hwnd,query):
    field=get_search_field(root,hwnd)
    return field is not None and input_query(field,hwnd,query)


def submit_query(field,hwnd):
    try:
        from pywinauto.keyboard import send_keys
        if foreground(hwnd) and focused(field):
            send_keys('{ENTER}')
            return True
    except Exception:
        pass
    return False


def track_marker(control):
    # Positive evidence for a track row, never a collection/artist/album row.
    aid=automation_id(control).casefold()
    name=norm(label(control))
    if any(x in aid for x in ('player','playlist','album','artist','podcast','audiobook','queue','history','searchhistory','suggestion')):
        return False
    return bool(re.search(r'(?:^|[^a-z])(?:track|song)(?:row|item|card|result|[-_]|$)',aid) or
                re.match(r'^(?:трек|песня|track|song)\s+\S+',name)) and control_type(control) in {'ListItem','DataItem','Group','Custom','Pane'}


# Track selection for the desktop 5.129.0 layout. Only the first visible
# search result is eligible, never a global transport control.

def search_tabs(root):
    rr=rect(root)
    if not rr:
        return None
    l,t,r,b=rr; height=b-t
    def choices(names):
        return [c for c in matching(root,names,('TabItem','Button','Hyperlink','Text'))
                if rect(c) and t+12<rect(c)[1]<t+height*.35]
    tops=choices(('Топ','Top'))
    tracks=choices(('Треки','Tracks'))
    pairs=[]
    for a in tops:
        ar=rect(a)
        for c in tracks:
            cr=rect(c)
            ah=ar[3]-ar[1]; ch=cr[3]-cr[1]
            if abs((ar[1]+ar[3])-(cr[1]+cr[3]))>max(ah,ch):
                continue
            if not (ar[2]<=cr[0]+3 and cr[0]-ar[2]<max(60,ah*3)):
                continue
            # Actual pill controls, not tiny text fragments. Width gives a
            # second sanity check for the layout seen in the screenshot.
            if not (20<=ah<=100 and 25<=ch<=110 and ar[2]-ar[0]>=35 and cr[2]-cr[0]>=40):
                continue
            pairs.append((a,c,ar,cr))
    if not pairs:
        # Electron may expose only the label bounds rather than the full
        # pill. Infer their enclosing geometry from the two adjacent labels.
        for a in tops:
            ar=rect(a); ax=(ar[0]+ar[2])/2; ay=(ar[1]+ar[3])/2
            for c in tracks:
                cr=rect(c); cx=(cr[0]+cr[2])/2; cy=(cr[1]+cr[3])/2
                scale=(cx-ax)/76.0
                if not (.65<=scale<=2.6 and abs(ay-cy)<7*scale):
                    continue
                fields=search_fields(root,True)
                if not any(rect(f) and 13*scale<ay-rect(f)[3]<110*scale for f in fields):
                    continue
                topbox=tuple(round(v) for v in (ax-30*scale,ay-18*scale,ax+30*scale,ay+18*scale))
                trackbox=tuple(round(v) for v in (cx-38*scale,cy-18*scale,cx+38*scale,cy+18*scale))
                pairs.append((a,c,topbox,trackbox))
    if not pairs:
        return None
    pairs.sort(key=lambda v:(v[2][1],v[2][0],control_type(v[0])=='Text',control_type(v[1])=='Text'))
    return pairs[0]


def click_screen(hwnd,point,hover=False):
    # No UIA InvokePattern on generic Play buttons. The mouse goes only to
    # the verified desktop music window and the specified screen point.
    try:
        import win32gui
        from pywinauto import mouse
        def safe():
            return (foreground(hwnd) and win32gui.IsWindow(hwnd) and
                    win32gui.GetAncestor(win32gui.WindowFromPoint(point),2)==hwnd)
        if not safe():
            return False
        if hover:
            mouse.move(coords=point)
            time.sleep(.25)
        if not safe():
            return False
        mouse.click(button='left',coords=point)
        return True
    except Exception:
        logging.debug('Music search click failed',exc_info=True)
        return False


def select_search_tracks(root,hwnd):
    tabs=search_tabs(root)
    if not tabs:
        return False
    _,tab,_,tr=tabs
    try:
        if tab.is_selected():
            return True
    except Exception:
        pass
    try:
        if tab.element_info.element.CurrentIsSelected:
            return True
    except Exception:
        pass
    return click_screen(hwnd,((tr[0]+tr[2])//2,(tr[1]+tr[3])//2))


def is_player_control(c):
    for _ in range(12):
        if c is None:
            break
        aid=packed(automation_id(c))
        if any(k in aid for k in ('playerbar','playbackbar','nowplaying','searchhistory','searchsuggestion','recentsearch')):
            return True
        try:
            c=c.parent()
        except Exception:
            break
    return False


def first_search_row(root,hwnd=None):
    """Identify first-row evidence and cover geometry using the search tab strip.

    Reference: Top at x253..313/y117..153, cover x257..297/y181..221.
    Only the top result band is eligible. If accessibility has no evidence of
    a row there, refuse instead of pressing the transport bar or another row.
    """
    tabs=search_tabs(root); rr=rect(root)
    if not tabs or not rr:
        return None
    _,_,ar,tr=tabs
    scale=(ar[3]-ar[1])/36.0
    left=ar[0]; bottom=max(ar[3],tr[3]); l,t,r,b=rr
    if not (.55<=scale<=2.8):
        return None
    x=round(left+24*scale); expected_y=bottom+48*scale
    # The whole allowed click region is above the middle of the window.
    # On short windows we decline rather than touch the fixed bottom player.
    if not (l<x<r and t<expected_y<t+(b-t)*.52):
        return None
    y0=bottom+15*scale; y1=min(bottom+79*scale,t+(b-t)*.52)
    if expected_y+8*scale>=y1:
        return None
    texts=[]; durations=[]; covers=[]; marked=[]
    labels=[]
    for c in nodes(root):
        cr=rect(c)
        if not cr or not visible(c):
            continue
        cx=(cr[0]+cr[2])/2; cy=(cr[1]+cr[3])/2
        if not (y0<cy<y1 and cr[0]>=left-10*scale and cr[2]<=r+3 and cr[3]-cr[1]<80*scale):
            continue
        if is_player_control(c):
            continue
        name=label(c).strip(); kind=control_type(c); key=norm(name)
        if name:
            labels.append(key)
        if re.fullmatch(r'\d{1,2}:\d{2}(?::\d{2})?',name) and cx>left+(r-left)*.55:
            durations.append(cy)
        if (kind=='Image' and abs(cx-x)<18*scale and abs(cy-expected_y)<24*scale
            and 12*scale<=cr[2]-cr[0]<=55*scale and 12*scale<=cr[3]-cr[1]<=55*scale):
            covers.append((cx,cy))
        if track_marker(c) and abs(cy-expected_y)<25*scale:
            marked.append(c)
        if (kind in ('Text','Hyperlink','ListItem','DataItem','Button') and name and
                left+42*scale<=cr[0]<left+(r-left)*.7 and cr[2]-cr[0]< (r-left)*.8 and
                not re.fullmatch(r'[\d: .]+',name) and
                key not in {norm(v) for v in (*PLAY,*PAUSE,*SEARCH_NAMES,*TRACK_NAMES,*OTHER_SECTIONS,'Топ','Top','Нравится','Добавить в коллекцию','Еще','Ещё','More')}):
            texts.append((cr[1],cr[0],name))
    if any(any(s in name for s in ('ничего не найдено','нет результатов','ничего не нашли','no results','no tracks found','загрузка','loading')) for name in labels):
        return None
    texts=sorted(set(texts))
    # Require a duration and title, an actual cover and title, or a semantic
    # track row and title. A loading placeholder or bare Play is insufficient.
    if not texts or not (durations or covers or marked):
        return visual_first_row(root,hwnd,left,expected_y,scale)
    y=expected_y
    if covers:
        x,y=min(covers,key=lambda v:abs(v[0]-x)+abs(v[1]-expected_y))
    elif durations:
        y=min(durations,key=lambda cy:abs(cy-expected_y))
    if not (left+5*scale<x<left+48*scale and y0<y<y1):
        return None
    names=tuple(dict.fromkeys(v[2] for v in texts))
    sig=('uia',tuple(norm(n) for n in names),tuple(sorted(norm(s) for s in labels if s)))
    return (round(x),round(y)),names,sig


def visual_row_signature(image,local_left,local_y,local_right,scale):
    """Recognize the layout of a first result without reading private text/OCR.

    The cover, title/artist text block and duration must all be visible.
    Returns a hash only, never saves or transmits a screenshot.
    """
    import hashlib
    from PIL import ImageStat
    def crop(box):
        box=tuple(round(x) for x in box)
        if box[0]<0 or box[1]<0 or box[2]>image.width or box[3]>image.height or box[0]>=box[2] or box[1]>=box[3]:
            return None
        return image.crop(box).convert('RGB')
    x=local_left+24*scale; y=local_y; r=local_right
    cover=crop((x-17*scale,y-17*scale,x+17*scale,y+17*scale))
    title=crop((local_left+55*scale,y-18*scale,min(local_left+325*scale,r-110*scale),y+16*scale))
    duration=crop((r-90*scale,y-10*scale,r-35*scale,y+11*scale))
    if any(im is None for im in (cover,title,duration)):
        return None
    cover_small=cover.resize((16,16))
    colors={tuple(v//24 for v in color) for color in cover_small.getdata()}
    # A real thumbnail must have visual detail. Grey loading skeletons do not.
    if len(colors)<7 or max(ImageStat.Stat(cover_small).stddev)<14:
        return None
    def has_text(im,min_ratio):
        gray=im.convert('L'); median=ImageStat.Stat(gray).median[0]
        vals=list(gray.getdata()); hits=sum(abs(v-median)>52 for v in vals)
        return min_ratio<=hits/len(vals)<=.60
    if not has_text(title,.012) or not has_text(duration,.016):
        return None
    digest=hashlib.sha256()
    for im in (cover,title,duration):
        digest.update(im.tobytes())
    return digest.hexdigest()


def visual_first_row(root,hwnd,left,y,scale):
    # Known desktop layout, verified window and search tab. Never use a
    # coordinate-only guess if the actual first result isn't visible.
    if not hwnd or not foreground(hwnd):
        return None
    try:
        from PIL import ImageGrab
        import win32gui
        rr=rect(root); l,t,r,b=rr
        point=(round(left+24*scale),round(y))
        if win32gui.GetAncestor(win32gui.WindowFromPoint(point),2)!=hwnd:
            return None
        # Capture only the first-row band in the selected window, not the
        # full desktop. No OCR, file writes or network use.
        top=round(y-23*scale); bottom=round(y+23*scale)
        im=ImageGrab.grab(bbox=(l,top,r,bottom),all_screens=True)
        if im.width!=r-l or im.height!=bottom-top:
            return None
        sig=visual_row_signature(im,left-l,y-top,r-l,scale)
        if sig:
            return point,(),('visual',sig)
    except Exception:
        logging.debug('Visual first-result fallback unavailable',exc_info=True)
    return None


async def playback_async(row):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    mgr=await Manager.request_async()
    sessions=[s for s in mgr.get_sessions() if session_match(s.source_app_user_model_id,row)]
    if len(sessions)!=1:
        return None
    s=sessions[0]; props=await s.try_get_media_properties_async()
    status=s.get_playback_info().playback_status
    # Windows enum: Playing = 4. Enum name varies across WinRT releases.
    return (str(props.title or ''),str(props.artist or ''),int(status)==4)


def playback(row):
    try:
        return asyncio.run(asyncio.wait_for(playback_async(row),timeout=2))
    except Exception:
        return None


def same_title(title,names):
    title=norm(title)
    return bool(title) and any(title==norm(n) for n in names)


def search_first(root,hwnd,op,query,row=None):
    activate_window(hwnd)
    field=get_search_field(root,hwnd)
    if field is None:
        return 'Яндекс Музыка открыта, но не нашёл поле поиска.'
    old=field_value(field)
    before=first_search_row(root,hwnd)
    if not input_query(field,hwnd,query):
        return 'Не удалось ввести название в поиск Яндекс Музыки.'
    if op=='search':
        return f'Ищу «{query}» в Яндекс Музыке.'
    repeated=old is not None and norm(old)==norm(query)
    start=time.monotonic(); deadline=start+16; tab_at=None; stable=None; count=0; submitted=False
    while time.monotonic()<deadline:
        time.sleep(.45)
        if not foreground(hwnd):
            return 'Яндекс Музыка не на переднем плане. Не нажимаю на другие окна.'
        elapsed=time.monotonic()-start
        if tab_at is None and elapsed>=1.0 and select_search_tracks(root,hwnd):
            tab_at=time.monotonic(); stable=None; count=0
            continue
        if tab_at is None and not submitted and elapsed>=3.0:
            submitted=True; submit_query(field,hwnd)
        if tab_at is None or time.monotonic()-tab_at<1.2:
            continue
        # Check the current field value when exposed by UI Automation.
        current=field_value(field)
        if current is not None and norm(current)!=norm(query):
            continue
        result=first_search_row(root,hwnd)
        if not result or (before and not repeated and (result[2]==before[2] or result[2][0]!=before[2][0])):
            stable=None;count=0;continue
        if result[2]==stable:
            count+=1
        else:
            stable=result[2];count=1
        if count<3:
            continue
        point,names,_=result
        prior=playback(row)
        if prior and prior[2] and same_title(prior[0],names):
            return f'Первый трек уже играет: {prior[0]}.'
        # The pre-click audio check may take time. Revalidate row and geometry.
        fresh=first_search_row(root,hwnd)
        if not fresh or fresh[2]!=result[2] or fresh[0]!=point:
            stable=None;count=0;continue
        if not click_screen(hwnd,point,hover=True):
            return 'Первый трек найден, но не удалось нажать на его обложку.'
        for _ in range(3):
            time.sleep(.6)
            after=playback(row)
            if after and after[2] and same_title(after[0],names):
                return f'Включил первый трек: {after[0]}.'
            if after and after[2] and not names and prior and after[:2]!=prior[:2]:
                return f'Нажал первый результат. Сейчас играет: {after[0]}.'
        return 'Нажал на обложку первого результата. Плеер не подтвердил запуск трека.'
    return f'Открыл поиск «{query}», но не смог надёжно определить первый трек. Старый трек не запускаю.'


def contains_query(query, texts):
    tokens=Counter(norm(query).split())
    available=Counter(norm(' '.join(texts)).split())
    return bool(tokens) and all(available[t]>=n for t,n in tokens.items())


def run_ui(op,row,query=''):
    existing=windows(row)
    window=existing[0] if existing else (wait_window(row) if op in {'play','wave','track','search'} else None)
    if not window:
        return 'Не нашёл окно настольной Яндекс Музыки. Обнови каталог приложений.'
    hwnd=window[0]
    try:
        import comtypes
        comtypes.CoInitialize()
        try:
            return ui_action(open_ui(window),hwnd,op,query,row)
        finally:
            comtypes.CoUninitialize()
    except Exception:
        logging.exception('Yandex Music UI Automation failed')
        return 'Окно Яндекс Музыки открыто, но управлять плеером не удалось. Подробности в jarvis.log.'


def ui_action(root,hwnd,op,query,row):
    if op in {'track','search'}:
        return search_first(root,hwnd,op,query,row)
    if op=='wave':
        wave=matching(root,('Включить Мою волну','Слушать Мою волну','Запустить Мою волну','Моя волна','My Wave'))
        if len(wave)==1 and invoke(wave[0],hwnd):
            return 'Нажал кнопку Моей волны.'
        return 'Не нашёл однозначную кнопку Моей волны в приложении.'
    controls=matching(root,CONTROLS[op])
    if len(controls)==1 and invoke(controls[0],hwnd):
        return 'Команда передана плееру.'
    if op=='play':
        # An already-playing player must not be toggled off.
        pause=matching(root,PAUSE)
        if len(pause)==1:
            return 'Музыка уже играет.'
        # First run may have no media session; use a dedicated My Wave control.
        return ui_action(root,hwnd,'wave','',row)
    return 'Не нашёл однозначный элемент управления Яндекс Музыкой.'


def execute(command,catalog):
    op,query=command
    row=primary(catalog)
    if op=='volume':
        return set_music_volume(row,query)
    if op=='open':
        if row and launch(row):
            return 'Открываю Яндекс Музыку.'
        return 'Не нашёл настольную Яндекс Музыку. Обнови список приложений.'
    if op=='close':
        import win32gui, win32con, win32process
        selected=windows(row)
        if not selected:
            return 'Не нашёл открытое окно Яндекс Музыки. Возможно, она в трее или уже закрыта.'
        media('pause',row)  # Closing to tray must not leave music playing if the player accepts pause.
        sent=[]
        for hwnd,pid,_ in selected:
            try:
                if win32gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1]==pid:
                    win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
                    sent.append(hwnd)
            except Exception:
                pass
        if not sent:
            return 'Не удалось отправить команду закрытия Яндекс Музыке.'
        time.sleep(.7)
        if all(not win32gui.IsWindow(h) or not win32gui.IsWindowVisible(h) for h in sent):
            return 'Окно Яндекс Музыки закрыто. Приложение может оставаться в трее.'
        return 'Отправил команду закрытия Яндекс Музыки.'
    if op in {'play','pause','next','previous','now'}:
        reply=media(op,row)
        if op=='now':
            return reply or 'Яндекс Музыка не сообщила название текущего трека.'
        if reply is True:
            return {'play':'Включаю музыку.','pause':'Ставлю музыку на паузу.','next':'Следующий трек.','previous':'Предыдущий трек.'}[op]
        if op!='play' and not windows(row):
            return 'Не нашёл активный плеер Яндекс Музыки.'
    return run_ui(op,row,query)
