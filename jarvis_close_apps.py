"""Explicit local close commands for Jarvis; graceful Windows window messages only."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import ntpath
import os
import re
import time
from launch_support import key


def packed(s):
    return re.sub(r'[^\w]+|_', '', s.casefold().replace('ё', 'е'))


# Exact variants, not arbitrary substrings or a fuzzy match.
GROUPS = {
    'yandex music': (('яндекс музыка', 'яндекс музыку', 'яндекс музыки', 'яндекс мьюзик', 'yandex music', 'yandexmusic', 'yandex music desktop'), ('YandexMusic', 'Yandex Music', 'YandexMusicDesktop', 'Яндекс Музыка', 'ЯндексМузыка')),
    'dota 2': (('дота', 'доту', 'дота два', 'доту два', 'дота 2', 'доту 2', 'dota', 'dota2', 'dota 2'), ('dota2',)),
    'cyberpunk 2077': (('киберпанк', 'кибер панк', 'сайбер панк', 'сайдбар панк', 'cyberpunk', 'cyberpunk 2077'), ('Cyberpunk2077',)),
    'counter strike 2': (('кс', 'кс два', 'кс 2', 'контр страйк', 'контр страйк два', 'cs2'), ('cs2',)),
    'discord': (('дискорд', 'дискорда', 'discord'), ('Discord',)),
    'telegram desktop': (('телеграм', 'телеграмм', 'telegram', 'telegram desktop'), ('Telegram',)),
    'spotify': (('спотифай', 'spotify'), ('Spotify',)),
    'steam': (('стим', 'steam'), ('steam',)),
    'opera gx': (('опера gx', 'оперу gx', 'опера джи икс', 'оперу джи икс', 'опера гх', 'opera gx'), ('opera',)),
    'opera': (('опера', 'оперу', 'opera'), ('opera',)),
    'google chrome': (('хром', 'гугл хром', 'chrome', 'google chrome'), ('chrome',)),
    'mozilla firefox': (('фаерфокс', 'файрфокс', 'firefox'), ('firefox',)),
    'microsoft edge': (('эдж', 'edge', 'microsoft edge'), ('msedge',)),
    'yandex browser': (('яндекс браузер', 'браузер яндекс', 'yandex browser'), ('browser',)),
    'visual studio code': (('вс код', 'ви эс код', 'vs code', 'vscode', 'visual studio code'), ('Code',)),
    'microsoft word': (('ворд', 'word', 'microsoft word'), ('WINWORD',)),
    'microsoft excel': (('эксель', 'excel', 'microsoft excel'), ('EXCEL',)),
    'microsoft powerpoint': (('пауэрпоинт', 'powerpoint', 'microsoft powerpoint'), ('POWERPNT',)),
    'notepad': (('блокнот', 'notepad'), ('notepad',)),
    'paint': (('пейнт', 'рисовалку', 'paint'), ('mspaint', 'paint')),
    'autocad': (('автокад', 'auto cad', 'autocad'), ('acad',)),
    'grand theft auto v': (('гта пять', 'гта 5', 'gta v', 'gta 5'), ('GTA5', 'GTA5_Enhanced')),
}
ALIAS = {packed(s): canonical for canonical, (variants, _) in GROUPS.items() for s in (canonical, *variants)}
PROTECTED = {packed(s) for s in ('explorer','winlogon','csrss','services','lsass','svchost','smss','system','dwm','taskhostw','sihost','shellexperiencehost','startmenuexperiencehost','searchhost','searchapp','runtimebroker','applicationframehost','python','pythonw','py','cmd','powershell','pwsh','conhost','windowsterminal','taskmgr','jarvis','launcher','update','msiexec','rundll32','dllhost','ollama','ollama app')}
BROWSERS = {'opera','chrome','msedge','firefox','browser','brave','vivaldi','chromium','waterfox','msedgewebview2'}
BROWSER_GROUPS = {'opera','opera gx','google chrome','mozilla firefox','microsoft edge','yandex browser'}


def canonical(name):
    return ALIAS.get(packed(name), key(name))


def close_request(command):
    text = re.sub(r'^(?:пожалуйста|будь добр)[\s,]+', '', command.strip(), flags=re.I)
    text = re.sub(r'[\s,]+пожалуйста$', '', text, flags=re.I)
    m = re.fullmatch(r'(?:закрой|закрыть|закройте|заверши|выключи)(?:\s+(.+))?', text, re.I)
    if not m:
        return None
    verb = text.split()[0]
    target = (m.group(1) or '').strip(' ,.!?')
    if verb == 'выключи' and canonical(target) not in GROUPS:
        return None  # Existing dialogue, Dota settings and other commands retain precedence.
    if verb == 'заверши' and not target.startswith(('приложение ', 'программу ', 'игру ')) and canonical(target) not in GROUPS:
        return None
    target = re.sub(r'^(?:мне\s+)?(?:приложение|программу|игру|окно)\s+', '', target, flags=re.I)
    if not target:
        return 'Назови приложение, которое нужно закрыть.', None
    if re.search(r'\b(?:и\s+(?:открой|закрой|запусти)|все|всё|компьютер|виндовс|windows|вкладк\w*|сайт|браузера)\b', target, re.I) or len(target) > 100:
        return 'Назови одно отдельное приложение. Вкладки браузера я не закрываю этой командой.', None
    return '', ('close_app_window', target)


def path_key(value):
    return ntpath.normcase(ntpath.normpath(value))


def catalog_executables(target, catalog, shortcut_resolver):
    wanted = canonical(target)
    rows = [] if catalog is None else catalog.entries()
    matches = [r for r in rows if r.get('kind') in {'file', 'appid', 'steam'} and canonical(r.get('name','')) == wanted]
    paths = set()
    for r in matches:
        value = r.get('target','')
        if not ntpath.isabs(value):
            continue
        if ntpath.splitext(value)[1].casefold() == '.lnk':
            value = shortcut_resolver(value)
        if value and ntpath.isabs(value) and ntpath.splitext(value)[1].casefold() == '.exe':
            paths.add(path_key(value))
    return paths


def select_windows(target, windows, paths=()):
    """Rows (hwnd,pid,exe,title), visible top-level windows only; no guessed title matches."""
    wanted = canonical(target)
    stems = {packed(s) for s in GROUPS.get(wanted, ((), ()))[1]}
    selected = []
    for row in windows:
        _, pid, exe, title = row
        stem = packed(ntpath.splitext(ntpath.basename(exe))[0])
        if pid == os.getpid() or not stem or stem in PROTECTED:
            continue
        # A browser window is never selected just because its current tab has an app name.
        if stem in BROWSERS and wanted not in BROWSER_GROUPS:
            continue
        if wanted == 'opera gx' and not ('operagx' in packed(exe) or packed(title).endswith('operagx')):
            continue
        exact = path_key(exe) in paths
        named = stem in stems or (wanted and canonical(ntpath.splitext(ntpath.basename(exe))[0]) == wanted)
        # Some Yandex Music releases use a generic executable name in a dedicated directory.
        # Require both components in its installation path, plus an exact app window title.
        dedicated = (wanted == 'yandex music' and ('yandexmusic' in packed(exe) or 'яндексмузык' in packed(exe))
                     and canonical(title) == wanted)
        if exact or named or dedicated:
            selected.append(row)
    # Distinct binaries can have similar names. Do not close either when uncertain.
    if len({path_key(row[2]) for row in selected}) > 1:
        return [], True
    return selected, False


def executable_path(pid):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ''
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        return buf.value if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ''
    finally:
        kernel.CloseHandle(handle)


def shortcut_target(value):
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            return win32com.client.Dispatch('WScript.Shell').CreateShortcut(value).TargetPath
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        return ''


def close_application(target, catalog):
    import win32gui
    import win32process
    import win32con
    windows = []
    def collect(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd, win32con.GW_OWNER):
                return True
            title = win32gui.GetWindowText(hwnd)
            if not title.strip():
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid != os.getpid():
                exe = executable_path(pid)
                if exe:
                    windows.append((hwnd, pid, exe, title))
        except Exception:
            pass
        return True
    win32gui.EnumWindows(collect, None)
    paths = catalog_executables(target, catalog, shortcut_target)
    chosen, ambiguous = select_windows(target, windows, paths)
    if ambiguous:
        return 'Нашёл несколько разных программ с похожим именем. Назови приложение точнее.'
    if not chosen:
        return 'Не нашёл открытое окно этого приложения. Возможно, оно свёрнуто в трей или работает в браузере.'
    sent = []
    for hwnd, pid, exe, _ in chosen:
        try:
            if (win32gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == pid
                    and path_key(executable_path(pid)) == path_key(exe)):
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                sent.append(hwnd)
        except Exception:
            continue
    if not sent:
        return 'Windows не разрешила закрыть это окно.'
    time.sleep(0.8)
    if all(not win32gui.IsWindow(h) or not win32gui.IsWindowVisible(h) for h in sent) and len(sent) == len(chosen):
        return 'Окно закрыто.' if len(sent) == 1 else 'Окна закрыты.'
    return 'Отправил команду закрытия. Проверь, не нужно ли сохранить данные или подтвердить выход.'
