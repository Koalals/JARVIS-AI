"""Dota-only screen and input adapter, invoked by explicit Jarvis commands."""
from dataclasses import dataclass
import ctypes
import logging
from ctypes import wintypes
from pathlib import Path
import subprocess
import time
import winreg
import win32api
import win32con
import win32gui
import win32process
from PIL import Image
from dota_vision import recognize


class DotaError(RuntimeError):
    pass


@dataclass
class Frame:
    hwnd: int
    bounds: tuple
    created: float
    image: Image.Image
    labels: list


def process_path(hwnd):
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ''
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        return buffer.value if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)) else ''
    finally:
        kernel.CloseHandle(handle)


class DotaDesktop:
    def window(self):
        windows = []
        def check(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == 'Dota 2' and Path(process_path(hwnd)).name.lower() == 'dota2.exe':
                windows.append(hwnd)
        win32gui.EnumWindows(check, None)
        return windows[0] if len(windows) == 1 else None

    def launch(self):
        if self.window():
            return
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
            directory = winreg.QueryValueEx(key, 'SteamPath')[0]
        executable = Path(directory)/'steam.exe'
        if not executable.is_file():
            raise DotaError('Не нашла Steam. Открой Dota вручную.')
        subprocess.Popen([str(executable), '-applaunch', '570'], shell=False)

    def activate(self):
        hwnd = self.window()
        if not hwnd:
            raise DotaError('Открой Dota и дождись главного меню.')
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        if win32gui.GetForegroundWindow() == hwnd:
            return
        # Windows may reject SetForegroundWindow when this call comes from
        # Jarvis's worker thread. Temporarily attach the input queues of the
        # current, foreground and Dota threads, then restore normal focus.
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        current_thread = kernel32.GetCurrentThreadId()
        foreground = win32gui.GetForegroundWindow()
        foreground_thread = win32process.GetWindowThreadProcessId(foreground)[0] if foreground else 0
        dota_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
        attached = []
        try:
            for source, target in ((current_thread, foreground_thread),
                                   (current_thread, dota_thread),
                                   (foreground_thread, dota_thread)):
                if source and target and source != target:
                    if user32.AttachThreadInput(source, target, True):
                        attached.append((source, target))
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetFocus(hwnd)
        finally:
            for source, target in reversed(attached):
                user32.AttachThreadInput(source, target, False)
        if win32gui.GetForegroundWindow() != hwnd:
            raise DotaError('Не удалось переключиться на окно Dota. Открой его на экране и повтори команду.')

    @staticmethod
    def bounds(hwnd):
        left, top = win32gui.ClientToScreen(hwnd, (0,0))
        _, _, width, height = win32gui.GetClientRect(hwnd)
        return left, top, width, height

    def snapshot(self):
        import mss
        hwnd = self.window()
        if not hwnd or win32gui.GetForegroundWindow() != hwnd or win32gui.IsIconic(hwnd):
            raise DotaError('Dota должна быть открыта на экране. В другом окне я не нажимаю кнопки.')
        bounds = self.bounds(hwnd)
        left, top, width, height = bounds
        if width < 640 or height < 400:
            raise DotaError('Окно Dota слишком маленькое для уверенного распознавания.')
        with mss.mss() as capture:
            shot = capture.grab({'left':left, 'top':top, 'width':width, 'height':height})
            image = Image.frombytes('RGB', shot.size, shot.rgb)
        created = time.monotonic()
        labels = recognize(image)
        # A real capture with few OCR labels is still useful for diagnostics
        # and for detecting the search state. Recognition remains fail-closed.
        return Frame(hwnd, bounds, created, image, labels)

    def _check_click_target(self, frame, screen_point, require_fresh=True):
        if ((require_fresh and time.monotonic()-frame.created > 3)
                or win32gui.GetForegroundWindow() != frame.hwnd
                or self.bounds(frame.hwnd) != frame.bounds):
            raise DotaError('Окно изменилось. Повтори команду, когда Dota будет на экране.')
        if Path(process_path(frame.hwnd)).name.lower() != 'dota2.exe':
            raise DotaError('Активное окно не принадлежит Dota.')
        hit = win32gui.WindowFromPoint(screen_point)
        if not hit or win32gui.GetAncestor(hit, win32con.GA_ROOT) != frame.hwnd:
            raise DotaError('Кнопка закрыта другим окном. Убери перекрытие и повтори команду.')

    def click(self, frame, point):
        x, y = point
        left, top, width, height = frame.bounds
        if not 0 < x < width or not 0 < y < height:
            raise DotaError('Кнопка оказалась за пределами окна.')
        screen_point = (left+int(x), top+int(y))
        self._check_click_target(frame, screen_point)
        if win32api.GetAsyncKeyState(win32con.VK_LBUTTON) & 0x8000:
            raise DotaError('Отпусти левую кнопку мыши и повтори команду.')
        original = win32api.GetCursorPos()
        logging.info('Dota click: client=%s screen=%s bounds=%s cursor_before=%s', point, screen_point, frame.bounds, original)
        win32api.SetCursorPos(screen_point)
        # Give the game's UI time to process pointer movement before pressing.
        time.sleep(.10)
        self._check_click_target(frame, screen_point)
        if win32api.GetCursorPos() != screen_point:
            raise DotaError('Курсор был перемещён. Повтори команду, не трогая мышь.')
        if win32api.GetAsyncKeyState(win32con.VK_LBUTTON) & 0x8000:
            raise DotaError('Отпусти левую кнопку мыши и повтори команду.')
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN,0,0,0,0)
        try:
            # Hold across several UI frames, rather than a down/up pair in one instant.
            time.sleep(.12)
        finally:
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP,0,0,0,0)
        time.sleep(.10)
        self._check_click_target(frame, screen_point, require_fresh=False)
        if win32api.GetCursorPos() != screen_point:
            raise DotaError('Курсор был перемещён после клика. Проверь выбранные роли.')
        # Remove hover highlight from the clicked control before the next OCR pass.
        # Only move to an uncovered location within the same game client; never click it.
        candidates = [original, (left+width//2, top+max(8,int(height*.08))),
                      (left+int(width*.15), top+int(height*.2))]
        for dest in candidates:
            if not (left < dest[0] < left+width and top < dest[1] < top+height):
                continue
            if max(abs(dest[0]-screen_point[0]), abs(dest[1]-screen_point[1])) < 100:
                continue
            hit = win32gui.WindowFromPoint(dest)
            if hit and win32gui.GetAncestor(hit, win32con.GA_ROOT) == frame.hwnd:
                if win32gui.GetForegroundWindow() == frame.hwnd and win32api.GetCursorPos() == screen_point:
                    win32api.SetCursorPos(dest)
                    time.sleep(.15)
                break
        logging.info('Dota mouse click sent once; cursor_after=%s', win32api.GetCursorPos())
