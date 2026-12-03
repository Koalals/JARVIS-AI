import re
HEADER = re.compile('^\\s*(?:(?:дж[ае]р\\s*в[ие][сз]|jarvis)[\\s,:.!?-]+)?(?:инструмент|мастерская)\\s+([^|\\n]{1,140}?)\\s*(?:\\||\\s+данные\\b)', re.I)

def command(raw):
    if not isinstance(raw, str):
        return None
    match = HEADER.match(raw)
    if match:
        return ('tool', (match[1].strip(), raw[match.end():].removeprefix(' ')))
    text = re.sub('^\\s*(?:(?:дж[ае]р\\s*в[ие][сз]|jarvis)[\\s,:.!?-]+)?', '', raw, flags=re.I).strip().rstrip('.!?')
    beat = re.fullmatch('длина бита\\s+(\\d{1,4})\\s+такт(?:а|ов)?\\s+(?:при|на)\\s+(\\d{1,3})(?:\\s*(?:bpm|бпм|ударов в минуту))?', text, re.I)
    if beat:
        return ('tool', ('music.bars', f'{beat[2]} {beat[1]} 4'))
    area = re.fullmatch('площадь комнаты\\s+(\\d+(?:[.,]\\d+)?)\\s+(?:на|[xх×])\\s+(\\d+(?:[.,]\\d+)?)(?:\\s+метр(?:а|ов)?)?', text, re.I)
    if area:
        return ('tool', ('geo.rect', f'{area[1]} {area[2]}'))
    return None

def dispatch(arg, cancel=None):
    from . import identify, execute, display
    if cancel is not None and cancel.is_set():
        return 'Отменено.'
    title, raw = arg
    try:
        return display(execute(identify(title), raw))
    except (ValueError, TypeError) as e:
        return str(e)

def open_panel(ui):
    from .panel import show
    return show(ui)

def visible_actions(root):
    import tkinter as tk
    from tkinter import ttk
    found = []

    def walk(widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Toplevel) or not child.winfo_ismapped():
                continue
            if isinstance(child, (tk.Button, ttk.Button, ttk.Checkbutton, tk.Checkbutton, tk.Radiobutton, ttk.Radiobutton)):
                caption = str(child.cget('text')).strip()
                if caption and str(child.cget('state')) != 'disabled':
                    found.append((caption, child))
            walk(child)
    walk(root)
    return found
