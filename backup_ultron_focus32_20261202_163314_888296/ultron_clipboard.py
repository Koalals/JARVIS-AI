"""App-local clipboard shortcuts, including Russian physical C/V/X/A keys."""
import tkinter as tk
from tkinter import ttk

TAG = 'UltronClipboardFocus'
KEYS = {'a':'all', 'c':'copy', 'v':'paste', 'x':'cut',
        'cyrillic_ef':'all', 'cyrillic_es':'copy', 'cyrillic_em':'paste',
        'cyrillic_che':'cut', 'ф':'all', 'с':'copy', 'м':'paste', 'ч':'cut'}
WINDOWS_KEYS = {65:'all',67:'copy',86:'paste',88:'cut'}
EDIT = (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox, ttk.Combobox, tk.Text)
SUPPORTED = EDIT + (ttk.Treeview, tk.Listbox)

def action_for(keysym, keycode, platform):
    if platform == 'win32' and keycode in WINDOWS_KEYS:
        return WINDOWS_KEYS[keycode]
    return KEYS.get(str(keysym).casefold())

def secret(w):
    if not isinstance(w,EDIT) or isinstance(w,tk.Text): return False
    try: return bool(w.cget('show'))
    except tk.TclError: return False

def writable(w):
    if isinstance(w, ttk.Widget):
        return not any(w.instate([s]) for s in ('disabled','readonly'))
    try: return str(w.cget('state')) == 'normal'
    except tk.TclError: return False

def selection(w):
    if isinstance(w, tk.Text):
        ranges = w.tag_ranges('sel')
        return w.get(ranges[0], ranges[1]) if len(ranges) >= 2 else ''
    if isinstance(w, ttk.Treeview):
        rows = []
        # Respect the display column order, including hidden columns.
        cols = tuple(w['columns'])
        display = tuple(w['displaycolumns'])
        if display == ('#all',): display = cols
        show = w['show']
        for item in w.selection():
            values = [str(w.item(item,'text'))] if 'tree' in show else []
            for col in display:
                try: values.append(str(w.set(item,col)))
                except tk.TclError: pass
            rows.append('\t'.join(values))
        return '\n'.join(rows)
    if isinstance(w, tk.Listbox):
        return '\n'.join(str(w.get(i)) for i in w.curselection())
    return w.get()[w.index('sel.first'):w.index('sel.last')] if w.selection_present() else ''

def select_all(w):
    if isinstance(w, tk.Text):
        w.tag_add('sel','1.0','end-1c')
    elif isinstance(w, ttk.Treeview):
        if str(w['selectmode']) == 'extended': w.selection_set(w.get_children())
    elif isinstance(w, tk.Listbox):
        if str(w['selectmode']) in ('extended','multiple'): w.selection_set(0,'end')
    else:
        w.selection_range(0,'end')
        w.icursor('end')

def dispatch(w, action):
    """Returns break only for handled controls. No OS-wide keyboard hooks."""
    if not isinstance(w,SUPPORTED) or action is None: return None
    try:
        if action == 'all': select_all(w)
        elif action in ('copy','cut'):
            if secret(w): return 'break'
            value = selection(w)
            if value:
                w.clipboard_clear(); w.clipboard_append(value)
                if action == 'cut' and isinstance(w,EDIT) and writable(w):
                    if isinstance(w,tk.Text): w.delete('sel.first','sel.last')
                    else: w.delete('sel.first','sel.last')
        elif action == 'paste' and isinstance(w,EDIT) and writable(w):
            try: value = w.clipboard_get()
            except tk.TclError: return 'break'
            # Keep standard selection replacement and widget validation/undo.
            if isinstance(w,tk.Text):
                ranges = w.tag_ranges('sel')
                if len(ranges) >= 2: w.replace(ranges[0],ranges[1],value)
                else: w.insert('insert',value)
                w.see('insert')
            else:
                # Single line fields must not accidentally include a line break.
                value = value.replace('\r\n',' ').replace('\r',' ').replace('\n',' ')
                if w.selection_present():
                    start = w.index('sel.first'); w.delete('sel.first','sel.last'); w.icursor(start)
                w.insert('insert',value)
    except tk.TclError:
        # Closed/disabled dialogs and unavailable clipboard are not fatal.
        pass
    return 'break'

def install(root):
    if getattr(root,'_ultron_clipboard_installed',False): return
    platform = root.tk.call('tk','windowingsystem')
    def attach(widget):
        if isinstance(widget,SUPPORTED):
            tags = widget.bindtags()
            if TAG not in tags: widget.bindtags((TAG,)+tags)
    def walk(w):
        attach(w)
        for child in w.winfo_children(): walk(child)
    def key(event):
        # Keep AltGr / Alt and unrelated app shortcuts untouched.
        if int(event.state)&(0x0008|0x0080|0x20000): return None
        return dispatch(event.widget,action_for(event.keysym,event.keycode,platform))
    root.bind_class(TAG,'<Control-KeyPress>',key)
    root.bind_all('<Map>',lambda e:attach(e.widget),add='+')
    root._ultron_clipboard_installed=True
    walk(root)
