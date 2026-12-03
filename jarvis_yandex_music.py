"""Direct Windows Yandex Music controls. No LLM, browser or account tokens."""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import json
import subprocess
import sys

import logging

import ntpath

import os

from pathlib import Path

import re

import time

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

@contextlib.contextmanager
def _com_scope():
    # RPC_E_CHANGED_MODE means this thread is already initialized. Never
    # uninitialize a COM apartment that we did not successfully initialize.
    ole=ctypes.WinDLL('ole32')
    init=ole.CoInitializeEx
    init.argtypes=[ctypes.c_void_p,ctypes.c_ulong]
    init.restype=ctypes.c_long
    hr=int(init(None,0)) & 0xffffffff
    if hr not in (0,1,0x80010106):
        raise OSError(f'CoInitializeEx failed: 0x{hr:08x}')
    try:
        yield
    finally:
        if hr in (0,1):ole.CoUninitialize()

def set_music_volume(row,percent):
    try:
        with _com_scope():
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
    try:
        with _com_scope():
            return win32com.client.Dispatch('WScript.Shell').CreateShortcut(path).TargetPath
    except Exception:
        return ''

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

PLAY = ('Воспроизвести','Воспроизведение','Кнопка воспроизведения','Слушать','Играть','Play','Продолжить','Продолжить воспроизведение')

PAUSE = ('Пауза','Приостановить','Pause','Поставить на паузу')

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

def track_marker(control):
    # Positive evidence for a track row, never a collection/artist/album row.
    aid=automation_id(control).casefold()
    name=norm(label(control))
    if any(x in aid for x in ('player','playlist','album','artist','podcast','audiobook','queue','history','searchhistory','suggestion')):
        return False
    return bool(re.search(r'(?:^|[^a-z])(?:track|song)(?:row|item|card|result|[-_]|$)',aid) or
                re.match(r'^(?:трек|песня|track|song)\s+\S+',name)) and control_type(control) in {'ListItem','DataItem','Group','Custom','Pane'}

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

# JARVIS_MUSIC_BACKGROUND_V6
# This backend deliberately has no simulated mouse/keyboard, foreground activation,
# window restoration, screen capture, global media keys or automatic app launch.
# The explicit "open Yandex Music" command is the only foreground exception.


def _bg_enabled(control):
    try:
        return bool(control.is_enabled())
    except Exception:
        return False


def _bg_controls(root, names, kinds):
    wanted={norm(n) for n in names}
    return distinct([c for kind in kinds for c in nodes(root,kind)
                     if _bg_enabled(c) and norm(label(c)) in wanted and not is_player_control(c)])


def _bg_pattern(control, name):
    try:
        return getattr(control,name)
    except Exception:
        return None


def _bg_selected(control):
    try:
        return bool(control.iface_selection_item.CurrentIsSelected)
    except Exception:
        pass
    try:
        return bool(control.is_selected())
    except Exception:
        pass
    try:
        if int(control.iface_toggle.CurrentToggleState)==1:return True
    except Exception:
        pass
    try:
        aria=str(control.element_info.element.CurrentAriaProperties or '')
        if re.search(r'(?:^|;)\s*(?:selected|pressed|checked)=true(?:;|$)',aria,re.I):return True
    except Exception:
        pass
    try:
        # MSAA STATE_SYSTEM_SELECTED (not the focused state).
        return bool(int(control.iface_legacy_iaccessible.CurrentState)&2)
    except Exception:
        return False


def _bg_usable(control):
    if not _bg_enabled(control):return False
    if any(_bg_pattern(control,p) is not None for p in ('iface_invoke','iface_selection_item')):return True
    obj=_bg_pattern(control,'iface_legacy_iaccessible')
    try:return bool(str(obj.CurrentDefaultAction or '').strip())
    except Exception:return False


def _bg_action(control, select=False):
    if not _bg_enabled(control):return False
    patterns=(('iface_selection_item','Select'),('iface_invoke','Invoke')) if select else (('iface_invoke','Invoke'),)
    for attr,method in patterns:
        obj=_bg_pattern(control,attr)
        if obj is not None:
            try:
                getattr(obj,method)()
                return True
            except Exception:
                # Do not try a second action after a provider has failed to respond.
                logging.debug('Background music UIA action failed',exc_info=True)
                return False
    obj=_bg_pattern(control,'iface_legacy_iaccessible')
    if obj is not None:
        try:
            if not str(obj.CurrentDefaultAction or '').strip():return False
            obj.DoDefaultAction()
            return True
        except Exception:
            logging.debug('Background music accessible action failed',exc_info=True)
    return False


def _bg_navigation(root):
    names={norm(n) for n in SEARCH_NAMES}
    bounds=rect(root)
    candidates=[]
    for node in nodes(root):
        name=norm(label(node)); aid=packed(automation_id(node))
        if name not in names and aid not in {'search','searchbutton','searchlink','searchnav','navsearch','sidebarsearch'}:
            continue
        if control_type(node)=='Edit' or is_player_control(node):continue
        # Only accept a named search control or its compact ancestor within
        # the left navigation, never a generic document or entire window.
        c=node
        for _ in range(4):
            cr=rect(c)
            if not cr or not bounds:break
            l,t,r,b=bounds
            if cr[0]>=l-4 and cr[2]<=l+(r-l)*.36 and cr[3]-cr[1]<=100:
                if _bg_usable(c):
                    candidates.append(c);break
            try:c=c.parent()
            except Exception:break
            if c is None:break
    return _bg_unique_action(candidates)

def _bg_edit(root, after_navigation=False):
    edits=[c for c in nodes(root,'Edit') if _bg_enabled(c) and not is_player_control(c)]
    known={norm(n) for n in SEARCH_NAMES}
    named=[c for c in edits if norm(label(c)) in known or any(x in norm(label(c))+' '+norm(automation_id(c)) for x in ('поиск','search'))]
    chosen=distinct(named or (edits if after_navigation else []))
    return chosen[0] if len(chosen)==1 else None


def _bg_value(field):
    for attr in ('iface_value','iface_legacy_iaccessible'):
        obj=_bg_pattern(field,attr)
        if obj is not None:
            try:return str(obj.CurrentValue or '')
            except Exception:pass
    return None


def _bg_set_value(field,query):
    for attr in ('iface_value','iface_legacy_iaccessible'):
        obj=_bg_pattern(field,attr)
        if obj is None:continue
        try:
            if attr=='iface_value' and obj.CurrentIsReadOnly:return False
            obj.SetValue(query)
            return True
        except Exception:
            logging.debug('Background search edit cannot be set',exc_info=True)
            return False
    return False


def _bg_unique_action(controls):
    available=[c for c in distinct(controls) if _bg_usable(c)]
    # Never choose one of multiple controls sharing the same action label.
    return available[0] if len(available)==1 else None


def _bg_search_tab(root):
    # In the user's desktop layout Tracks is a pill alongside Top. Avoid other
    # similarly named library/collection labels. No coordinates used for input.
    tops=_bg_controls(root,('Топ','Top'),('TabItem','Button','Hyperlink','Text'))
    tracks=_bg_controls(root,('Треки','Tracks'),('TabItem','Button','Hyperlink','Text'))
    candidates=[]
    for c in tracks:
        cr=rect(c)
        if not cr:continue
        for t in tops:
            tr=rect(t)
            if tr and tr[0]<cr[0] and abs((tr[1]+tr[3])-(cr[1]+cr[3]))<=32:
                candidates.append(c);break
    candidates=distinct(candidates)
    actionable=[c for c in candidates if _bg_usable(c)]
    return actionable[0] if len(actionable)==1 else (candidates[0] if len(candidates)==1 else None)


def _bg_row_title(row):
    ignore={norm(n) for n in (*PLAY,*PAUSE,*TRACK_NAMES,*OTHER_SECTIONS,*SEARCH_NAMES)}
    # The row's title should be the first text item, not the artist or duration.
    rr=rect(row)
    texts=[]
    for c in nodes(row):
        if control_type(c) not in ('Text','Hyperlink') or is_player_control(c):continue
        name=label(c).strip();cr=rect(c)
        if not name or norm(name) in ignore or re.fullmatch(r'[\d: .]+',name):continue
        if cr and rr and rr[0]<=cr[0]<rr[2] and rr[1]<=cr[1]<rr[3]:texts.append((cr[1],cr[0],name))
    if texts:return min(texts)[2]
    # A row may explicitly expose its title in its own accessible name.
    name=label(row).strip()
    m=re.match(r'^(?:трек|песня|track|song)\s+[:«]?\s*(.+?)\s*»?$',name,re.I)
    return m.group(1) if m else ''


def _bg_first_row(root,tab):
    """Return first semantic track row and its exact playable control; never skip rows."""
    tr=rect(tab);bounds=rect(root)
    if not tr or not bounds:return None
    l,t,r,b=bounds
    # Search result region is below the filter and above the bottom transport.
    # Geometry is used only to order accessibility objects, never to click.
    def in_results(c):
        cr=rect(c)
        return bool(cr and cr[1]>=tr[3]-2 and cr[0]>=tr[0]-max(180,(r-l)*.20)
                    and cr[3]<=b-50 and cr[2]<=r+4 and not is_player_control(c))
    rows=[c for c in nodes(root) if track_marker(c) and in_results(c)]
    # Some Electron builds expose a list item with no track automation ID.
    # Treat every compact list/data row in the Tracks view as a candidate;
    # its position, not the presence of a play button, determines first place.
    for kind in ('ListItem','DataItem'):
        for c in nodes(root,kind):
            cr=rect(c)
            if not cr or not in_results(c):continue
            if 15<=cr[3]-cr[1]<=130 and cr[2]-cr[0]>=100 and _bg_row_title(c):
                rows.append(c)
    rows=distinct(rows)
    if not rows:return None
    rows.sort(key=lambda c:(rect(c)[1],rect(c)[0],-(rect(c)[2]-rect(c)[0])))
    first=rows[0];title=_bg_row_title(first)
    if not title:return None
    # Do not silently choose the second/third item if the first is inaccessible.
    # When a parent exposes nested row clones, use only controls inside the first.
    if not _bg_enabled(first):return None
    names=(*PLAY, 'Включить', 'Play track','Воспроизвести трек',f'Воспроизвести {title}',f'Слушать {title}',f'Play {title}')
    play=_bg_unique_action(_bg_controls(first,names,('Button','Hyperlink','Custom')))
    pause=_bg_unique_action(_bg_controls(first,PAUSE,('Button','Hyperlink','Custom')))
    # Never invoke an unlabelled row or a generic player transport button.
    if play is None and pause is None:return (title,first,None,None)
    return title,first,play,pause


def _bg_snapshot(root):
    tab=_bg_search_tab(root)
    if tab is None or not _bg_selected(tab):return None
    return _bg_first_row(root,tab)


def _bg_wait_for(check, seconds=5, guard=lambda:True):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if not guard():return None
        result=check()
        if result:return result
        time.sleep(.16)
    return None


def _bg_search(root, hwnd, op, query, row, guard):
    try:
        from jarvis_track_language import canonical_title
        query=canonical_title(query)
    except ImportError:
        pass  # Also works on V4, without removing the existing V5 language module.
    field=_bg_edit(root)
    if field is None:
        button=_bg_navigation(root)
        if button is None or not guard() or not _bg_action(button):return 'BG: search navigation unavailable'
        field=_bg_wait_for(lambda:_bg_edit(root,True),3,guard)
    if field is None:return 'BG: accessible search edit unavailable'
    old=_bg_value(field)
    previous=_bg_snapshot(root)
    old_title=norm(previous[0]) if previous else None
    if not guard():return 'BG: player unexpectedly took foreground'
    if old is None or norm(old)!=norm(query):
        if not _bg_set_value(field,query):return 'BG: search field does not support background value changes'
    # SetValue may trigger live search. If this app exposes a dedicated submit
    # control (not the navigation link), invoke it; never send Enter globally.
    submits=_bg_controls(root,('Найти','Выполнить поиск','Искать','Submit search','Search submit'),('Button',))
    submit=_bg_unique_action(submits)
    if submit is not None and (not guard() or not _bg_action(submit)):return 'BG: search submit failed'
    selected=False;last_key=None;stable_since=0
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        if not guard():return 'BG: player unexpectedly took foreground'
        field=_bg_edit(root,True)
        if field is None or norm(_bg_value(field) or '')!=norm(query):
            time.sleep(.16);continue
        tab=_bg_search_tab(root)
        if tab is None:
            time.sleep(.16);continue
        if not _bg_selected(tab):
            if not selected:
                if not _bg_action(tab,select=True):return 'BG: Tracks filter is not accessible'
                selected=True
            time.sleep(.16);continue
        current=_bg_first_row(root,tab)
        if current is None:
            last_key=None;time.sleep(.16);continue
        title,first,play,pause=current;key=norm(title)
        # Value changes alone are not proof of new results. Require changed
        # first result when searching a new query. Ambiguous stale results fail closed.
        if old_title and old is not None and norm(old)!=norm(query) and key==old_title:
            last_key=None;time.sleep(.16);continue
        now=time.monotonic()
        if key!=last_key:
            last_key=key;stable_since=now;time.sleep(.16);continue
        if now-stable_since<.35:
            time.sleep(.16);continue
        if op=='search':return 'Готово.'
        if not play and not pause:return 'BG: first track has no accessible play control'
        state=playback(row)
        if state and state[2] and norm(state[0])==key:return 'Готово.'
        if pause and not play:
            # Already playing is accepted only with matching system metadata.
            return 'BG: cannot verify already playing first track'
        if not guard():return 'BG: focus changed before playback'
        # Refresh the target after media lookup; do not act on a recycled row.
        fresh=_bg_snapshot(root)
        if not fresh or norm(fresh[0])!=key or fresh[2] is None:return 'BG: first track changed before playback'
        if not _bg_action(fresh[2]):return 'BG: first track cannot be invoked in background'
        def confirmed():
            state=playback(row)
            return state and state[2] and norm(state[0])==key
        if _bg_wait_for(confirmed,4,guard):return 'Готово.'
        return 'BG: first track playback not confirmed by Windows'
    return 'BG: fresh Tracks results unavailable without foreground input'


def _bg_wave(root,row,guard):
    candidates=_bg_controls(root,('Включить Мою волну','Слушать Мою волну','Запустить Мою волну','Play My Wave'),('Button','Hyperlink'))
    button=_bg_unique_action(candidates)
    if button is None:
        navigation=_bg_unique_action(_bg_controls(root,('Моя волна','My Wave'),('Button','Hyperlink','TabItem')))
        if navigation is None or not guard() or not _bg_action(navigation):return 'BG: My Wave navigation unavailable'
        button=_bg_wait_for(lambda:_bg_unique_action(_bg_controls(root,('Включить Мою волну','Слушать Мою волну','Запустить Мою волну','Play My Wave'),('Button','Hyperlink'))),3,guard)
    if button is None or not guard() or not _bg_action(button):return 'BG: explicit My Wave play button unavailable'
    if _bg_wait_for(lambda: (playback(row) or ('','',False))[2],4,guard):return 'Готово.'
    return 'BG: My Wave playback not confirmed'


def _bg_local_ui(op,row,query=''):
    existing=windows(row)
    if len(existing)!=1:return 'BG: open the desktop Yandex Music once; no unique window available'
    hwnd=existing[0][0]
    import win32gui
    from pywinauto import Desktop
    was_foreground=foreground(hwnd)
    def guard():
        return bool(win32gui.IsWindow(hwnd) and (was_foreground or not foreground(hwnd)))
    root=Desktop(backend='uia').window(handle=hwnd).wrapper_object()
    if not guard():return 'BG: player unexpectedly took foreground'
    if op in ('track','search'):return _bg_search(root,hwnd,op,query,row,guard)
    if op=='wave':return _bg_wave(root,row,guard)
    return 'BG: unsupported operation without media session'


def _bg_diagnostic():
    from pywinauto import Desktop
    from collections import Counter
    w=windows(None)
    info={'windows':len(w),'com_mode':getattr(sys,'coinit_flags',None)}
    if len(w)!=1:return info
    root=Desktop(backend='uia').window(handle=w[0][0]).wrapper_object()
    all_nodes=nodes(root)
    info['uia_nodes']=len(all_nodes)
    info['control_types']=dict(Counter(control_type(c) for c in all_nodes))
    edit=_bg_edit(root,True); tab=_bg_search_tab(root); nav=_bg_navigation(root)
    info['search_navigation']=nav is not None
    info['search_field']=edit is not None
    info['search_value_pattern']=bool(edit is not None and _bg_pattern(edit,'iface_value') is not None)
    info['tracks_filter']=tab is not None
    info['tracks_selected']=bool(tab is not None and _bg_selected(tab))
    first=_bg_first_row(root,tab) if tab is not None else None
    info['first_row']=first is not None
    info['first_play']=bool(first and first[2] is not None)
    info['media_session']=playback(None) is not None
    # Avoid dumping current song names, account names, search text or other private contents.
    known={norm(s) for s in (*SEARCH_NAMES,'Треки','Tracks','Топ','Top','Моя волна','My Wave')}
    info['recognized_navigation_labels']=[{'name':label(c),'type':control_type(c),'action':_bg_usable(c)} for c in all_nodes if norm(label(c)) in known][:30]
    return info


def _bg_worker(payload):
    # New Python process; no GUI or voice modules have imported COM yet.
    sys.coinit_flags=0
    import pywinauto
    if payload.get('diagnose'):return _bg_diagnostic()
    op=payload.get('op')
    if op not in ('track','search','wave'):raise ValueError('Invalid background command')
    return _bg_local_ui(op,payload.get('row'),payload.get('query',''))


def _bg_call_worker(payload):
    # No console window, no shell, no foreground input. Bounded lifetime.
    kwargs={'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}
    try:
        p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--bg-worker'],
                         input=json.dumps(payload,ensure_ascii=True),text=True,encoding='utf-8',
                         errors='replace',capture_output=True,timeout=30,**kwargs)
        if p.returncode!=0:
            logging.warning('Background worker exited %s: %s',p.returncode,p.stderr[-1200:])
            return {'error':'worker failed','detail':p.stderr[-800:]}
        return json.loads(p.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {'error':'worker timeout'}
    except Exception as e:
        logging.exception('Background worker failed')
        return {'error':type(e).__name__}


def _bg_run_ui(op,row,query=''):
    if len(windows(row))!=1:return 'BG: open the desktop Yandex Music once; no unique window available'
    result=_bg_call_worker({'op':op,'row':row,'query':query})
    if isinstance(result,str):return result
    return 'BG: '+str(result)


def _bg_execute_detail(command,catalog):
    op,query=command;row=primary(catalog)
    if op=='volume':return set_music_volume(row,query)
    if op=='open':
        # This is an explicit request to open the window, not a music command.
        window=wait_window(row)
        return 'Открываю Яндекс Музыку.' if window else 'BG: desktop app not found'
    if op=='close':
        import win32gui,win32con,win32process
        selected=windows(row)
        if not selected:return 'BG: no Yandex Music window'
        media('pause',row)
        for hwnd,pid,_ in selected:
            if win32gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1]==pid:
                win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
        if _bg_wait_for(lambda:all(not win32gui.IsWindow(h) or not win32gui.IsWindowVisible(h) for h,_,_ in selected),3):
            return 'Готово.'
        return 'BG: close not confirmed'
    if op in {'play','pause','next','previous','now'}:
        reply=media(op,row)
        if op=='now':return reply or 'BG: no music metadata'
        if reply is True:return 'Готово.'
        # No fallback to global media keys, foreground controls or the wrong player.
        return 'BG: Yandex Music media session unavailable or rejected command'
    return _bg_run_ui(op,row,query)


def execute(command,catalog):
    op,query=command
    try:
        reply=_bg_execute_detail(command,catalog)
        logging.info('Yandex Music background %s: %s',op,reply)
        if op=='now':return reply if reply.startswith('Сейчас: ') else 'Не получается.'
        ok=reply in ('Готово.','Открываю Яндекс Музыку.')
        if op=='volume':ok=reply==f'Громкость Яндекс Музыки: {query} процентов.'
        return 'Готово.' if ok else 'Не получается.'
    except Exception:
        logging.exception('Yandex Music background command failed')
        return 'Не получается.'


if __name__=='__main__' and sys.argv[1:]==['--bg-worker']:
    try:
        result=_bg_worker(json.loads(sys.stdin.read()))
    except Exception as exc:
        result={'error':type(exc).__name__,'detail':str(exc)}
    print(json.dumps(result,ensure_ascii=True))


# JARVIS_MUSIC_CDP_V82
_v7_bg_run_ui = _bg_run_ui
def _bg_run_ui(op, row, query=''):
    if op in ('track','search'):
        from jarvis_music_cdp import run_music
        return run_music(op,query)
    return _v7_bg_run_ui(op,row,query)


# JARVIS_MUSIC_CDP_V9
_v82_music_route = route
_v82_run_ui = _bg_run_ui
def route(raw):
    from jarvis_music_v9 import music_route
    return music_route(raw, _v82_music_route, ACTION)
def _bg_run_ui(op,row,query=''):
    if op in ('track','search','artist','likes'):
        from jarvis_music_v9 import run_music
        return run_music(op,query)
    return _v82_run_ui(op,row,query)

_v82_execute_detail = _bg_execute_detail
def _bg_execute_detail(command,catalog):
    if command[0] in ('pause','play','next','previous','volume'):
        from jarvis_music_v9 import run_music
        return run_music(command[0],command[1])
    return _v82_execute_detail(command,catalog)


# JARVIS_RED_PROTOCOL_V1
_protocol_original_route = route
_protocol_original_execute = execute
_PROTOCOL_PHRASE = 'протокол красная шапочка'
_PROTOCOL_URL = 'https://www.pornhub.com/'
_PROTOCOL_TITLE = 'Highway to Hell'
_PROTOCOL_ARTIST = 'AC/DC'


def _protocol_matches(raw):
    if not isinstance(raw, str):
        return False
    raw = re.sub(r'^(?:эй[\s,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)(?:\b|$)[\s,.!?:;–—-]*', '', raw.strip(), flags=re.I)
    return norm(raw) in ('протокол красная шапочка', 'протокол красной шапочки', 'протоколы красная шапочка', 'протоколы красной шапочки', 'протокола красная шапочка', 'протокола красной шапочки')


def route(raw):
    if _protocol_matches(raw):
        return '', (ACTION, ('red_protocol', ''))
    return _protocol_original_route(raw)


def _protocol_play_exact():
    # Reuse the existing loopback-only CDP transport and exact-match selectors.
    # Never fall back to a different song or inject OS input.
    from jarvis_music_v9 import CDP, wait_status, stable_result, MusicError
    query = _PROTOCOL_TITLE + ' ' + _PROTOCOL_ARTIST
    with CDP() as c:
        c.expected_title = _PROTOCOL_TITLE
        c.expected_artist = _PROTOCOL_ARTIST
        c.deadline = time.monotonic() + 11
        try:
            old = c.call('status', query=query)
            same = bool(old.get('query_matches') and old.get('search_route'))
            old_list = old.get('list_key', '')
            if not old.get('search_route') or not old.get('search_field'):
                c.call('navigate')
                wait_status(c, query, lambda s:s.get('search_route') and s.get('search_field'), 3, 'Protocol: search page not open')
            if not same:
                c.call('query', query=query)
            wait_status(c, query, lambda s:s.get('query_matches') and s.get('tracks_tab'), 4, 'Protocol: query not confirmed')
            c.call('tracks', query=query)
            wait_status(c, query, lambda s:s.get('query_matches') and s.get('tracks_selected'), 2.5, 'Protocol: tracks tab not selected')
            c.call('scroll_results', query=query)
            def ready(s):
                return bool(s.get('query_matches') and s.get('tracks_selected') and s.get('results_region') and not s.get('busy') and s.get('at_top') and s.get('artist_match') and norm(s.get('first_title', '')) == norm(_PROTOCOL_TITLE) and s.get('first_key') and s.get('list_key') and (same or not old_list or s['list_key'] != old_list) and (s.get('first_play') or s.get('confirmed')))
            first = stable_result(c, query, ready, timeout=4)
            key = first['first_key']
            if not first.get('confirmed'):
                c.call('play_first', query=query, key=key)
            wait_status(c, query, lambda s:s.get('query_matches') and s.get('first_key')==key and s.get('artist_match') and norm(s.get('first_title',''))==norm(_PROTOCOL_TITLE) and s.get('confirmed'), 3, 'Protocol: exact track playback not confirmed')
        finally:
            c.deadline = None
            c.expected_artist = c.expected_title = ''
    return True


def execute(command, catalog):
    if command != ('red_protocol', ''):
        return _protocol_original_execute(command, catalog)
    # Open the browser immediately; continue with the music even if it fails.
    # The normal Jarvis worker executes this function, not Ollama or Tk's thread.
    browser_ok = False
    music_ok = False
    try:
        from launch_support import open_in_opera_gx
        open_in_opera_gx(_PROTOCOL_URL)
        browser_ok = True
    except Exception:
        logging.exception('Red protocol: browser launch failed')
    try:
        music_ok = _protocol_play_exact() is True
    except Exception:
        logging.exception('Red protocol: exact track playback failed')
    logging.info('Red protocol: browser_launch=%s exact_music=%s', browser_ok, music_ok)
    return 'Готово.' if browser_ok and music_ok else 'Не получается.'


# JARVIS_ARTIST_REPAIR_961
_artist_repair_previous_bg_run_ui = _bg_run_ui
def _bg_run_ui(op, row, query=''):
    if op in ('artist', 'track'):
        from jarvis_music_artist_fix import handles, run_artist
        if handles(op, query):
            return run_artist(query)
    return _artist_repair_previous_bg_run_ui(op, row, query)

# JARVIS_TITLE_PRIORITY_962
_title_priority_previous_route = route
_title_priority_previous_bg = _bg_run_ui
def route(raw):
    from jarvis_music_artist_fix import route_request
    resolved = route_request(raw)
    if resolved is not None:
        return '', (ACTION, resolved)
    return _title_priority_previous_route(raw)
def _bg_run_ui(op, row, query=''):
    if op == 'track_exact':
        from jarvis_music_artist_fix import run_exact
        return run_exact(query)
    if op == 'track_ambiguous':
        return 'BG: ambiguous song title; specify the performer'
    return _title_priority_previous_bg(op, row, query)
