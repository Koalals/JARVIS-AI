import json, queue, threading, tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
from . import catalog, find, execute, display, run_batch

def show(dashboard=None, standalone=None):
    root = dashboard.root if dashboard is not None else standalone
    old = getattr(root, '_ultron_tools_window', None)
    if old is not None and old.winfo_exists():
        old.deiconify()
        old.lift()
        old.focus_set()
        return old
    win = tk.Toplevel(root) if dashboard is not None else root
    root._ultron_tools_window = win
    win.title('Джарвис  /  Мастерская')
    win.geometry('960x630')
    win.minsize(720, 460)
    frame = ttk.Frame(win, padding=12)
    frame.pack(fill='both', expand=True)
    frame.columnconfigure(0, weight=1)
    frame.columnconfigure(1, weight=2)
    frame.rowconfigure(2, weight=1)
    query = tk.StringVar(master=win)
    group = tk.StringVar(master=win, value='Все разделы')
    fav_only = tk.BooleanVar(master=win)
    batch = tk.BooleanVar(master=win)
    import ultron_hub as hub
    try:
        stars = set(json.loads(hub.get('ul2_favorites', '[]')))
    except (ValueError, TypeError):
        stars = set()
    ttk.Label(frame, text='Мастерская', font=('Segoe UI', 18, 'bold')).grid(row=0, column=0, sticky='w', pady=(0, 8))
    search = ttk.Entry(frame, textvariable=query)
    search.grid(row=1, column=0, sticky='ew', padx=(0, 8))
    filt = ttk.Frame(frame)
    filt.grid(row=1, column=1, sticky='ew')
    groups = ['Все разделы', *dict.fromkeys((t.group for _, t in catalog()))]
    combo = ttk.Combobox(filt, state='readonly', textvariable=group, values=groups, width=25)
    combo.pack(side='left')
    ttk.Checkbutton(filt, text='Избранное', variable=fav_only).pack(side='left', padx=5)
    if dashboard is not None:
        ttk.Button(frame, text='Диагностика Джарвиса', command=lambda: diagnostics(win)).grid(row=0, column=1, sticky='e')
    left = ttk.Frame(frame)
    left.grid(row=2, column=0, sticky='nsew', padx=(0, 9), pady=(8, 0))
    left.rowconfigure(0, weight=1)
    left.columnconfigure(0, weight=1)
    tree = ttk.Treeview(left, show='tree', selectmode='browse')
    tree.grid(row=0, column=0, sticky='nsew')
    tree.column('#0', width=270, minwidth=150)
    scroll = ttk.Scrollbar(left, orient='vertical', command=tree.yview)
    scroll.grid(row=0, column=1, sticky='ns')
    tree.configure(yscrollcommand=scroll.set)
    right = ttk.Frame(frame)
    right.grid(row=2, column=1, sticky='nsew', pady=(8, 0))
    right.columnconfigure(0, weight=1)
    right.rowconfigure(3, weight=1)
    right.rowconfigure(6, weight=2)
    title = ttk.Label(right, font=('Segoe UI', 12, 'bold'), wraplength=460)
    title.grid(row=0, column=0, sticky='w')
    hint = ttk.Label(right, wraplength=470)
    hint.grid(row=1, column=0, sticky='ew', pady=(3, 7))
    bar = ttk.Frame(right)
    bar.grid(row=2, column=0, sticky='ew')
    star = ttk.Button(bar, text='В избранное')
    star.pack(side='left')
    example = ttk.Button(bar, text='Пример')
    example.pack(side='left')
    file_button = ttk.Button(bar, text='Выбрать WAV')
    batchbox = ttk.Checkbutton(bar, text='Пакет', variable=batch)
    batchbox.pack(side='right')
    inp = scrolledtext.ScrolledText(right, wrap='word', height=5, undo=True, font=('Consolas', 10))
    inp.grid(row=3, column=0, sticky='nsew', pady=4)
    controls = ttk.Frame(right)
    controls.grid(row=4, column=0, sticky='ew')
    runbtn = ttk.Button(controls, text='Выполнить  ·  Ctrl+Enter')
    runbtn.pack(side='left')
    status = ttk.Label(controls, text='')
    status.pack(side='left', padx=8)
    label = ttk.Frame(right)
    label.grid(row=5, column=0, sticky='ew', pady=(9, 2))
    ttk.Label(label, text='Результат').pack(side='left')
    out = scrolledtext.ScrolledText(right, wrap='word', height=8, font=('Consolas', 10))
    out.grid(row=6, column=0, sticky='nsew')
    out.configure(state='disabled')
    updates = queue.Queue()
    active = None
    ticket = 0
    selected = None
    drafts = {}
    result = ''
    cancel = threading.Event()

    def replace(w, v):
        w.delete('1.0', 'end')
        w.insert('1.0', v)

    def output(v):
        nonlocal result
        result = v
        out.configure(state='normal')
        replace(out, v[:200000])
        out.configure(state='disabled')
        if len(v) > 200000:
            status.configure(text='Показана часть. Сохранение — целиком.')

    def choose_wav():
        path = filedialog.askopenfilename(parent=win, filetypes=[('PCM WAV', '*.wav')])
        if path:
            replace(inp, path)
    file_button.configure(command=choose_wav)

    def save():
        if not result:
            return
        path = filedialog.asksaveasfilename(parent=win, defaultextension='.txt', filetypes=[('Текст', '*.txt')])
        if path:
            try:
                from pathlib import Path
                Path(path).write_text(result, encoding='utf-8')
            except OSError as e:
                messagebox.showerror('Сохранение', str(e), parent=win)

    def copy():
        if result:
            win.clipboard_clear()
            win.clipboard_append(result)
    ttk.Button(label, text='Сохранить…', command=save).pack(side='right')
    ttk.Button(label, text='Копировать', command=copy).pack(side='right')

    def sample():
        if selected:
            replace(inp, json.dumps([selected.example, selected.example], ensure_ascii=False, indent=2) if batch.get() else selected.example)

    def batch_change():
        if not selected:
            return
        raw = inp.get('1.0', 'end-1c')
        if batch.get():
            replace(inp, json.dumps([raw], ensure_ascii=False, indent=2))
            hint.configure(text='JSON-массив строк. Каждая строка — отдельный запуск с собственным результатом.')
        else:
            try:
                items = json.loads(raw)
                if isinstance(items, list) and items and isinstance(items[0], str):
                    replace(inp, items[0])
            except ValueError:
                pass
            hint.configure(text=selected.hint)
    batchbox.configure(command=batch_change)
    example.configure(command=sample)

    def select(event=None):
        nonlocal selected, ticket
        ids = tree.selection()
        new = next((t for _, t in catalog() if ids and t.key == ids[0]), None)
        if new is selected:
            return
        if selected:
            drafts[selected.key] = (inp.get('1.0', 'end-1c'), batch.get())
        ticket += 1
        selected = new
        batch.set(False)
        output('')
        status.configure(text='')
        file_button.pack_forget()
        if not selected:
            title.configure(text='Совпадений нет')
            hint.configure(text='Измени запрос или выбери другой раздел.')
            replace(inp, '')
            return
        title.configure(text=selected.title)
        hint.configure(text=selected.hint)
        star.configure(text='★ Убрать' if selected.key in stars else '☆ В избранное')
        batchbox.configure(state='normal' if selected.batch else 'disabled')
        if selected.example == 'демо.wav':
            file_button.pack(side='left')
        default = 'мои данные' if selected.key.startswith('hub.') and dashboard is not None else selected.example
        raw, many = drafts.get(selected.key, (default, False))
        replace(inp, raw)
        batch.set(many)
        if many:
            hint.configure(text='JSON-массив строк для пакетного запуска.')

    def refresh(*args):
        key = selected.key if selected else None
        tree.delete(*tree.get_children())
        items = [t for t in find(query.get()) if (group.get() == groups[0] or t.group == group.get()) and (not fav_only.get() or t.key in stars)]
        for t in items:
            tree.insert('', 'end', iid=t.key, text=('★ ' if t.key in stars else '') + t.title)
        if items:
            ident = key if key and tree.exists(key) else items[0].key
            tree.selection_set(ident)
            tree.see(ident)
        select()

    def favorite():
        if not selected:
            return
        changed = stars ^ {selected.key}
        try:
            hub.set_pref('ul2_favorites', json.dumps(sorted(changed)))
        except Exception as e:
            messagebox.showerror('Избранное', str(e), parent=win)
            return
        stars.clear()
        stars.update(changed)
        star.configure(text='★ Убрать' if selected.key in stars else '☆ В избранное')
        refresh()
    star.configure(command=favorite)

    def poll():
        nonlocal active
        try:
            version, answer, ok = updates.get_nowait()
        except queue.Empty:
            win.after(45, poll)
            return
        active = None
        runbtn.configure(state='normal')
        if version == ticket:
            status.configure(text='Готово' if ok else 'Ошибка ввода')
            output(answer)

    def launch(event=None):
        nonlocal active
        if active is not None or not selected:
            return 'break'
        tool = selected
        raw = inp.get('1.0', 'end-1c')
        many = batch.get()
        version = ticket
        cancel.clear()
        status.configure(text='Выполняется…')
        runbtn.configure(state='disabled')

        def work():
            try:
                answer = display(run_batch(tool, raw, cancel) if many else execute(tool, raw))
                ok = True
            except Exception as e:
                answer = str(e)
                ok = False
            updates.put((version, answer, ok))
        active = threading.Thread(target=work, daemon=True)
        active.start()
        win.after(45, poll)
        return 'break'

    def close():
        cancel.set()
        win.destroy()
    runbtn.configure(command=launch)
    tree.bind('<<TreeviewSelect>>', select)
    query.trace_add('write', refresh)
    group.trace_add('write', refresh)
    fav_only.trace_add('write', refresh)
    win.bind('<Control-Return>', launch)
    win.protocol('WM_DELETE_WINDOW', close)
    refresh()
    search.focus_set()
    return win

def diagnostics(parent):
    from .profiling import RECORDER
    win = tk.Toplevel(parent)
    win.title('Диагностика Джарвиса')
    win.geometry('830x440')
    ttk.Label(win, text='Запусти запись и повтори действие в Джарвисе. Через 30 секунд появится отчёт.', wraplength=750).pack(padx=10, pady=8, anchor='w')
    out = scrolledtext.ScrolledText(win, height=12, font=('Consolas', 10))
    out.pack(fill='both', expand=True, padx=10)
    own = False
    timer = None

    def stop():
        nonlocal own, timer
        if timer:
            win.after_cancel(timer)
            timer = None
        if own:
            RECORDER.stop()
            own = False
        out.delete('1.0', 'end')
        out.insert('1.0', RECORDER.report())

    def begin():
        nonlocal own, timer
        if RECORDER.active:
            return
        try:
            RECORDER.start()
        except ValueError as e:
            messagebox.showerror('Замер', str(e), parent=win)
            return
        own = True
        out.delete('1.0', 'end')
        out.insert('1.0', 'Идёт запись. Можно вернуться в главное окно.')
        timer = win.after(30000, stop)
    row = ttk.Frame(win)
    row.pack(fill='x', padx=10, pady=8)
    ttk.Button(row, text='Записать 30 секунд', command=begin).pack(side='left')
    ttk.Button(row, text='Завершить замер', command=stop).pack(side='left', padx=5)
    from . import failures, latency

    def timings():
        out.delete('1.0', 'end')
        out.insert('1.0', latency.report())
    ttk.Button(row, text='Отклик ИИ', command=timings).pack(side='left')

    def errors():
        out.delete('1.0', 'end')
        out.insert('1.0', failures.report())
    ttk.Button(row, text='Журнал ошибок', command=errors).pack(side='left')
    ttk.Button(row, text='Очистить журнал', command=lambda: (failures.clear(), errors())).pack(side='left', padx=5)
    win.bind('<Destroy>', lambda e: RECORDER.stop() if e.widget == win and own else None)
    win.protocol('WM_DELETE_WINDOW', lambda: (stop(), win.destroy()))
    out.insert('1.0', RECORDER.report())
