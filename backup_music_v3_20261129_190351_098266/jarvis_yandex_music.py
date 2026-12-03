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


def route(raw):
    # Keep punctuation in titles (except terminal punctuation) and version numbers.
    text = re.sub(r'^(?:эй[ ,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,.!?:;–—-]*', '', raw.strip(), flags=re.I)
    text = re.sub(r'^(?:пожалуйста|будь добр)[\s,]+', '', text, flags=re.I)
    text = re.sub(r'[\s,]+пожалуйста[.!?]*$', '', text, flags=re.I)
    text = ' '.join(text.rstrip(' !?.,').split())
    low = text.casefold().replace('ё','е')
    def result(op, arg=''):
        return '', (ACTION, (op,arg))
    # Explicit website commands and unrelated applications retain their old routes.
    if re.fullmatch(rf'(?:открой|открои|открыть|откройте|запусти|запустить|покажи)\s+(?:(?:мне|приложение|программу)\s+)*{APP}', low):
        return result('open')
    if re.fullmatch(rf'(?:закрой|закрыть|закройте|выключи|заверши)\s+(?:(?:мне|приложение|программу|окно)\s+)*{APP}', low):
        return result('close')
    if re.fullmatch(r'(?:поставь|включи|сделай)\s+(?:(?:музыку\s+)?на\s+)?паузу(?:\s+(?:музыки|музыку|в музыке))?|(?:останови|выключи|приостанови)\s+(?:музыку|воспроизведение)', low):
        return result('pause')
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


def track_section(root, tracks_only=False):
    # Search views sometimes expose a heading, sometimes only a group label.
    all_nodes=nodes(root)
    headings=[c for c in all_nodes if visible(c) and norm(label(c)) in TRACK_NAMES and rect(c) and control_type(c) in {'Text','Header','Group','Pane','List','Custom'}]
    headings.sort(key=lambda c:(rect(c)[1],rect(c)[0]))
    if not headings:
        tabs=[c for c in all_nodes if visible(c) and norm(label(c)) in TRACK_NAMES and rect(c) and control_type(c) in {'TabItem','Button','Hyperlink'}]
        def selected(c):
            try:
                return c.is_selected()
            except Exception:
                return False
        headings=[c for c in tabs if selected(c) or tracks_only]
        headings.sort(key=lambda c:(rect(c)[1],rect(c)[0]))
    if not headings:
        return None
    h=headings[0]; hr=rect(h)
    # Prefer actual named list/group over mere screen coordinates.
    if control_type(h) in {'Group','Pane','List','Custom'} and len(nodes(h))>1:
        return (h,hr[1],hr[3])
    bottom=rect(root)[3] if rect(root) else hr[1]+10000
    for c in all_nodes:
        # Exclude the fixed playback bar, not just other search sections.
        aid=automation_id(c).casefold()
        cr=rect(c)
        if cr and cr[1]>hr[3] and any(x in aid for x in ('playerbar','player-bar','nowplaying','now-playing','playbackbar','playback-bar')):
            bottom=min(bottom,cr[1])
        if not visible(c) or norm(label(c)) not in OTHER_SECTIONS or control_type(c) not in {'Text','Header','Group','Pane','List','Custom'}:
            continue
        cr=rect(c)
        if cr and cr[1]>=hr[3] and cr[1]<bottom:
            bottom=cr[1]
    return (root,hr[3],bottom)


def play_button(control):
    if control_type(control) not in {'Button','Hyperlink'} or not visible(control):
        return False
    n=norm(label(control))
    return n in {norm(x) for x in PLAY} or bool(re.match(r'^(?:воспроизвести|слушать|play)\s+\S',n))


def row_info(row):
    children=nodes(row)
    labels=[label(row)]+[label(c) for c in children if control_type(c) in {'Text','Hyperlink','ListItem','DataItem'} and visible(c)]
    excluded={norm(x) for x in (*PLAY,*PAUSE,*SEARCH_NAMES,*TRACK_NAMES,*OTHER_SECTIONS)}
    result=[]
    for t in labels:
        if norm(t) and norm(t) not in excluded and not re.fullmatch(r'[\d: .]+',t) and t not in result:
            result.append(t)
    return result


def first_track_results(root, tracks_only=False):
    section=track_section(root, tracks_only)
    candidates=[]
    # Explicit track rows may be accessible without a section heading.
    scope,top,bottom=section if section else (root,-100000,100000)
    def within(c):
        r=rect(c)
        if not (r and visible(c) and top<=r[1]<bottom):
            return False
        # Never use elements from the playback bar or search history.
        parent=c
        for _ in range(10):
            aid=automation_id(parent).casefold()
            if any(x in aid for x in ('playerbar','player-bar','nowplaying','now-playing','playbackbar','playback-bar','searchhistory','search-history','searchsuggestion','search-suggestion')):
                return False
            try:
                parent=parent.parent()
            except Exception:
                break
            if parent is None or control_type(parent) in {'Window','Document'}:
                break
        return True
    controls=nodes(scope)
    for row in controls:
        if not within(row) or not track_marker(row):
            continue
        titles=row_info(row)
        if not titles:
            continue
        plays=[c for c in nodes(row) if play_button(c)]
        if len(plays)==1:
            candidates.append((row,plays[0],titles,False))
        elif not plays:
            # Double-click an explicitly identified track row only, never a guess.
            candidates.append((row,row,titles,True))
    if section:
        # Some Electron versions expose generic rows with a play button and title,
        # not a dedicated track type. Use only buttons inside the Tracks section.
        for b in controls:
            if not within(b) or not play_button(b):
                continue
            parent=b
            for _ in range(5):
                try:
                    parent=parent.parent()
                except Exception:
                    break
                if parent is None or control_type(parent) in {'Window','Document'} or not within(parent):
                    break
                children=nodes(parent)
                if len(children)>36 or sum(play_button(c) for c in children)>1:
                    break
                texts=row_info(parent)
                if texts:
                    candidates.append((parent,b,texts,False));break
    # Sort in visual result order, not UIA traversal order; merge duplicate rows.
    result=[]; seen=set()
    for row,button,titles,dbl in sorted(candidates,key=lambda v:(rect(v[0])[1],rect(v[0])[0],v[3])):
        try:
            key=tuple(button.element_info.runtime_id)
        except Exception:
            key=()
        key=key or (rect(button),norm(label(button)))
        if key in seen:
            continue
        seen.add(key); result.append((row,button,titles,dbl))
    return result


def result_signature(rows):
    return tuple(tuple(norm(t) for t in row[2]) for row in rows[:8])


def click_track(row,hwnd):
    _,button,_,dbl=row
    if not dbl:
        return invoke(button,hwnd)
    try:
        if foreground(hwnd) and visible(button):
            button.double_click_input()
            return True
    except Exception:
        pass
    return False


def select_tracks_tab(root,hwnd):
    # Only an explicitly named track filter; never click album/playlist suggestions.
    tabs=matching(root,('Треки','Tracks','Песни','Songs','Все треки','All tracks'),('TabItem','Button','Hyperlink'))
    for tab in tabs:
        if control_type(tab)=='TabItem':
            try:
                if tab.is_selected():
                    return False
            except Exception:
                pass
        if invoke(tab,hwnd):
            return True
    return False


def search_first(root,hwnd,op,query):
    field=get_search_field(root,hwnd)
    if field is None:
        return 'Яндекс Музыка открыта, но поле поиска недоступно. Покажи окно поиска.'
    prior_value=field_value(field)
    before=result_signature(first_track_results(root))
    if not input_query(field,hwnd,query):
        return 'Не удалось ввести название в поиск Яндекс Музыки.'
    if op=='search':
        return f'Ищу «{query}» в Яндекс Музыке.'
    same_query=prior_value is not None and norm(prior_value)==norm(query)
    start=time.monotonic(); deadline=start+14; stable=None; count=0; submitted=False; selected_tab=False
    while time.monotonic()<deadline:
        time.sleep(.45)
        if not selected_tab and time.monotonic()-start>1.0:
            selected_tab=select_tracks_tab(root,hwnd)
            if selected_tab:
                stable=None;count=0
                time.sleep(.55)
        rows=first_track_results(root, selected_tab)
        signature=result_signature(rows)
        # Require changed results or a repeated identical search; no stale playback.
        if rows and (same_query or signature!=before) and time.monotonic()-start>1.0:
            if signature==stable:
                count+=1
            else:
                stable=signature;count=1
            if count>=2:
                # User expressly wants the first result, not exact/unique matching.
                if click_track(rows[0],hwnd):
                    return f'Включаю первый трек по запросу «{query}».'
                return 'Первый трек найден, но не удалось нажать воспроизведение.'
        else:
            stable=None;count=0
        if not submitted and not rows and time.monotonic()-start>3.0:
            submitted=True
            submit_query(field,hwnd)
    return f'Поиск «{query}» открыт, но первый трек недоступен для автоматического запуска. Покажи окно с результатами поиска.'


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
        return search_first(root,hwnd,op,query)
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
