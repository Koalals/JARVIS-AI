"""App-local clipboard shortcuts, including Russian physical C/V/X/A keys."""
import tkinter as tk
import sys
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

def _windows_modifiers():
    # GetKeyState reflects the state associated with the window thread's key message.
    # Tk state masks are platform-specific, especially under non-English layouts.
    if sys.platform!='win32':return None
    try:
        import ctypes
        user32=ctypes.WinDLL('user32',use_last_error=True)
        state=user32.GetKeyState;state.argtypes=[ctypes.c_int];state.restype=ctypes.c_short
        return bool(state(0x11)&0x8000),bool(state(0x12)&0x8000)
    except (OSError,AttributeError):return None

def event_action(keysym,keycode,state,platform,modifiers=None):
    if platform=='win32' and modifiers is not None:
        ctrl,alt=modifiers
        if alt:return None # AltGr must not trigger edit shortcuts
        if not (ctrl or state&0x0004):return None
    else:
        if not state&0x0004 or state&(0x0008|0x0080|0x20000):return None
    return action_for(keysym,keycode,platform)

def read_clipboard(w):
    try:return w.clipboard_get()
    except tk.TclError:
        if sys.platform!='win32':raise
    # Native Unicode text fallback if Tk cannot negotiate the clipboard format.
    import ctypes
    from ctypes import wintypes
    u=ctypes.WinDLL('user32',use_last_error=True);k=ctypes.WinDLL('kernel32',use_last_error=True)
    u.OpenClipboard.argtypes=[wintypes.HWND];u.OpenClipboard.restype=wintypes.BOOL
    u.GetClipboardData.argtypes=[wintypes.UINT];u.GetClipboardData.restype=wintypes.HANDLE
    u.CloseClipboard.argtypes=[];u.CloseClipboard.restype=wintypes.BOOL
    k.GlobalLock.argtypes=[wintypes.HGLOBAL];k.GlobalLock.restype=ctypes.c_void_p
    k.GlobalUnlock.argtypes=[wintypes.HGLOBAL];k.GlobalUnlock.restype=wintypes.BOOL
    k.GlobalSize.argtypes=[wintypes.HGLOBAL];k.GlobalSize.restype=ctypes.c_size_t
    if not u.OpenClipboard(None):raise tk.TclError('Буфер обмена занят. Повтори вставку.')
    try:
        handle=u.GetClipboardData(13) # CF_UNICODETEXT
        if not handle:raise tk.TclError('В буфере обмена нет текста.')
        size=k.GlobalSize(handle)
        if not 2<=size<=16*1024*1024:raise tk.TclError('Недопустимый размер текста в буфере.')
        ptr=k.GlobalLock(handle)
        if not ptr:raise tk.TclError('Не удалось прочитать буфер обмена.')
        try:return ctypes.string_at(ptr,size).decode('utf-16-le',errors='replace').split('\x00',1)[0]
        finally:k.GlobalUnlock(handle)
    finally:u.CloseClipboard()

def attach(widget):
    if isinstance(widget,SUPPORTED):
        tags=widget.bindtags()
        if not tags or tags[0]!=TAG:widget.bindtags((TAG,)+tuple(t for t in tags if t!=TAG))

def attach_tree(w):
    attach(w)
    for child in w.winfo_children():attach_tree(child)

def paste_field(w,replace_all=False):
    """Explicit Paste button, independent of keyboard dispatch. Raises on empty clipboard."""
    if not isinstance(w,EDIT) or not writable(w):return
    value=read_clipboard(w)
    if not value:raise tk.TclError('В буфере обмена нет текста.')
    if isinstance(w,tk.Text):
        ranges=w.tag_ranges('sel')
        if replace_all:w.replace('1.0','end-1c',value)
        elif len(ranges)>=2:w.replace(ranges[0],ranges[1],value)
        else:w.insert('insert',value)
        w.see('insert')
    else:
        value=value.replace('\r\n',' ').replace('\r',' ').replace('\n',' ')
        if replace_all:w.delete(0,'end');w.icursor(0)
        elif w.selection_present():
            start=w.index('sel.first');w.delete('sel.first','sel.last');w.icursor(start)
        w.insert('insert',value)
    w.focus_set()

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
            paste_field(w)
    except tk.TclError:
        # Closed/disabled dialogs and unavailable clipboard are not fatal.
        pass
    return 'break'

def install(root):
    if getattr(root,'_ultron_clipboard_installed',False):return
    platform=root.tk.call('tk','windowingsystem')
    def key(event):
        if action_for(event.keysym,event.keycode,platform) is None:return None
        native=_windows_modifiers() if platform=='win32' else None
        return dispatch(event.widget,event_action(event.keysym,event.keycode,int(event.state),platform,native))
    def popup(event):
        w=event.widget
        if not isinstance(w,SUPPORTED):return None
        menu=tk.Menu(root,tearoff=False)
        for title,action in (('Копировать','copy'),('Вставить','paste'),('Вырезать','cut'),('Выделить всё','all')):
            disabled=(action in ('copy','cut') and secret(w)) or (action in ('paste','cut') and (not isinstance(w,EDIT) or not writable(w)))
            menu.add_command(label=title,command=lambda a=action:dispatch(w,a),state='disabled' if disabled else 'normal')
        try:menu.tk_popup(event.x_root,event.y_root)
        finally:menu.grab_release();menu.destroy()
        return 'break'
    # Generic KeyPress uses the physical Windows VK code even if keysym is Cyrillic or undefined.
    root.bind_class(TAG,'<KeyPress>',key)
    root.bind_class(TAG,'<Button-3>',popup)
    root.bind_all('<Map>',lambda e:attach(e.widget),add='+')
    root.bind_all('<FocusIn>',lambda e:attach(e.widget),add='+')
    root._ultron_clipboard_installed=True
    attach_tree(root)
