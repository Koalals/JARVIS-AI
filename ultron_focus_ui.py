"""Compact, reversible interface above ULTRON 3.0 ARENA; no data deletion."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk
import ultron_arena_ui as a
import ultron_ui as u
import ultron_forge as f
from ultron_clipboard import install as install_clipboard

MAIN=(('COMMAND CENTER','Главная'),('CONVERSATIONS','Диалог'),('BEAT STUDIO','Музыка / FL Studio'),('ARENA','Dota 2'),('TASKS','Задачи'),('U_PROJECTS','Проекты'),('TOOLS','Протоколы'))
EXTRA=(('U_VOICE','Голос и нейросети'),('U_HEALTH','Система и диагностика'),('CALENDAR','Календарь'),('U_VAULT','Документы'),('MEMORY','Память'),('NEXUS','Файлы и инструменты'))
ARCHIVE=(('FORGE','Полный каталог FORGE'),('U_TIME','Привычки и рабочее время'),('U_MISSIONS','Автоматизация'),('WORKFLOWS','Старые сценарии'),('KNOWLEDGE','Старые заметки'),('AI CORE','Настройки моделей'),('AGENTS','Агенты'))
# Hero data, ranks, counterpicks, items, profile/history/form, match KDA/economy, practice.
DOTA_IDS=frozenset(('D01','D04','D05','D06','D09','D11','D12','D13','D16','D17','D18','D30'))

class Dashboard(a.Dashboard):
    def __init__(self,j):
        self.focus_full_arena=False
        super().__init__(j)
        self.root.title('ULTRON 3.2 / FOCUS')
        self.root.bind('<F5>',lambda e:self.more_menu())
        install_clipboard(self.root)
        self.feed.appendleft(('FOCUS','7 основных разделов • Ctrl+C / V / A / X'))
    def sidebar_ui(self):
        p=self.sidebar;p.configure(width=204,bg=u.PANEL,highlightthickness=0)
        logo=tk.Frame(p,bg=u.PANEL);logo.pack(fill='x',padx=15,pady=(18,18))
        self.label('◈  ULTRON',22,u.ACCENT,True,logo).pack(anchor='w')
        self.label('3.2  /  FOCUS',9,u.DIM,True,logo).pack(anchor='w',pady=(4,0))
        for key,title in MAIN:
            b=self.button(p,title,lambda k=key:self.navigate(k),anchor='w',padx=12)
            b.pack(fill='x',padx=9,pady=2);self.nav[key]=b
        self.more_button=self.button(p,'Настройки и ещё  ▾',self.more_menu,anchor='w',padx=12)
        self.more_button.pack(fill='x',padx=9,pady=(14,3))
        v=tk.Frame(p,bg=u.CARD);v.pack(side='bottom',fill='x',padx=9,pady=9)
        self.label('ГОЛОС',9,u.DIM,True,v).pack(anchor='w',padx=9,pady=(7,2))
        self.voice_state=self.label('Ожидание',9,u.DIM,False,v,wraplength=170);self.voice_state.pack(fill='x',pady=4)
        self.wave=tk.Canvas(v,bg=u.CARD,height=25,width=1,highlightthickness=0);self.wave.pack(fill='x')
        self.mic=self.button(v,'Слушать',self.j.listen);self.mic.pack(fill='x',padx=5)
        self.focus_btn=self.button(v,'Тихий режим',self.toggle_focus);self.focus_btn.pack(fill='x',padx=5,pady=(0,5))
        self.highlight('COMMAND CENTER')
    def more_menu(self):
        menu=tk.Menu(self.root,tearoff=False,bg=u.CARD,fg=u.TEXT,activebackground='#402729',activeforeground=u.ACCENT)
        for key,title in EXTRA:menu.add_command(label=title,command=lambda k=key:self.navigate(k))
        menu.add_separator()
        archive=tk.Menu(menu,tearoff=False,bg=u.CARD,fg=u.TEXT,activebackground='#402729',activeforeground=u.ACCENT)
        for key,title in ARCHIVE:archive.add_command(label=title,command=lambda k=key:self.navigate(k))
        archive.add_command(label='Все 60 инструментов ARENA',command=lambda:self.open_arena_tool('G01'))
        menu.add_cascade(label='Архив расширенных функций',menu=archive)
        try:menu.tk_popup(self.more_button.winfo_rootx(),self.more_button.winfo_rooty()+self.more_button.winfo_height())
        finally:menu.grab_release()
    def home_ui(self):
        h=self.home;h.columnconfigure(0,weight=3);h.columnconfigure(1,weight=2);h.rowconfigure(1,weight=3);h.rowconfigure(2,weight=1)
        intro=tk.Frame(h,bg=u.BG);intro.grid(row=0,column=0,columnspan=2,sticky='ew',padx=12,pady=(10,14))
        self.label('Главная',26,u.TEXT,True,intro).pack(anchor='w')
        self.label('Чем займёмся сегодня?',11,u.DIM,False,intro).pack(anchor='w',pady=(4,0))
        core=self.panel_card(h,'ULTRON / ЯДРО',1,0);self.canvas=tk.Canvas(core,bg='#0d1017',width=1,height=1,highlightthickness=0);self.canvas.pack(fill='both',expand=True)
        self.overview={};row=tk.Frame(core,bg=u.PANEL);row.pack(fill='x',pady=(4,0))
        for k,title in [('core','Система'),('voice','Голос'),('llm','Ollama')]:
            fr=tk.Frame(row,bg=u.PANEL);fr.pack(side='left',expand=True,fill='x');self.label(title,9,u.DIM,False,fr).pack();self.overview[k]=self.label('—',11,u.MINT,True,fr);self.overview[k].pack()
        # Legacy status updater expects these; keep them invisible, no duplicated panels.
        hidden=tk.Frame(h,bg=u.PANEL)
        for k in ('memory','agents','system'):self.overview[k]=self.label('—',9,u.DIM,False,hidden)
        self.provider_labels={k:self.label('—',9,u.DIM,False,hidden) for k in ('ollama','fast','reason','code','vision','cloud')}
        self.agent_labels={k:self.label('—',9,u.DIM,False,hidden) for k in ('CODING','RESEARCH','TASK','MEMORY','SYSTEM')}
        self.memcanvas=tk.Canvas(hidden);self.memtext=self.label('—',9,u.DIM,False,hidden);self.feed_labels=[self.label('—',9,u.DIM,False,hidden) for _ in range(5)]
        self.hub_tiles={k:self.label('—',9,u.DIM,False,hidden) for k in ('projects','completed','habits','minutes')}
        quick=self.panel_card(h,'БЫСТРЫЙ ДОСТУП',1,1)
        for title,desc,key in [('Диалог','Вопросы, команды и голос','CONVERSATIONS'),('Создать бит','ACE-Step • FL Studio','BEAT STUDIO'),('Dota 2','Матчи, герои, контрпики','ARENA'),('Задачи','Планы и напоминания','TASKS')]:
            box=tk.Frame(quick,bg=u.CARD);box.pack(fill='both',expand=True,pady=5)
            self.button(box,title+'  →',lambda k=key:self.navigate(k),anchor='w',padx=12).pack(fill='x')
            self.label(desc,10,u.DIM,False,box).pack(anchor='w',padx=12,pady=(0,7))
        today=self.panel_card(h,'ЗАДАЧИ НА СЕГОДНЯ',2,0);self.timeline=[]
        for _ in range(2):
            label=self.label('—',10,u.TEXT,False,today,anchor='w',wraplength=410,justify='left');label.pack(fill='x',expand=True,pady=3);self.timeline.append(label)
        self.button(today,'Все задачи  →',lambda:self.navigate('TASKS')).pack(fill='x')
        system=self.panel_card(h,'СОСТОЯНИЕ ПК',2,1);self.gauges=tk.Canvas(system,bg=u.PANEL,width=1,height=1,highlightthickness=0);self.gauges.pack(fill='both',expand=True);self.temps=self.label('CPU —  GPU —',9,u.DIM,False,system);self.temps.pack(fill='x')
    def beat_tab(self,p):
        super().beat_tab(p)
        # Move setup/repair and optional preset management into two dropdowns.
        def collapse(names,label):
            for row in p.winfo_children():
                if not isinstance(row,tk.Frame):continue
                buttons={str(w.cget('text')):w for w in row.winfo_children() if isinstance(w,tk.Button)}
                if not all(name in buttons for name in names):continue
                hidden=[buttons[name] for name in names]
                for w in hidden:w.pack_forget()
                def show():
                    menu=tk.Menu(self.root,tearoff=False,bg=u.CARD,fg=u.TEXT,activebackground='#402729',activeforeground=u.ACCENT)
                    for w in hidden:menu.add_command(label=w.cget('text'),command=w.invoke)
                    try:menu.tk_popup(btn.winfo_rootx(),btn.winfo_rooty()+btn.winfo_height())
                    finally:menu.grab_release()
                btn=self.button(row,label,show);btn.pack(side='right',padx=3)
                break
        collapse(('Настройки музыки','Установить ИИ','Восстановить бит','Проверить ИИ'),'Настройки и ремонт ▾')
        collapse(('Оценка / теги','Сохранить пресет','Загрузить пресет'),'Пресеты и теги ▾')
        self.output(self.beat_output,'ACE-Step — создание музыки. Выбери параметры и нажми «Создать бит». Для быстрого эскиза выбери 10–15 секунд. Установка, проверка и восстановление находятся в меню «Настройки и ремонт».')
    def build_arena(self,p):
        super().build_arena(p)
        top=next(w for w in p.winfo_children() if w.grid_info().get('row')==0)
        self.arena_heading.configure(text='Dota 2')
        for w in top.winfo_children():
            if isinstance(w,tk.Label) and w is not self.arena_heading:w.configure(text='Основное • разбор завершённых матчей')
        bar=next(w for w in p.winfo_children() if w.grid_info().get('row')==1)
        self.focus_domain=next(w for w in bar.winfo_children() if isinstance(w,ttk.Combobox) and w is not self.arena_group_box)
        self.focus_domain.pack_forget()
        self.focus_advanced=[self.arena_load,self.arena_unload,self.arena_refresh_toggle]
        for w in self.arena_output.master.master.winfo_children():
            if isinstance(w,tk.Frame):
                self.focus_advanced.extend(b for b in w.winfo_children() if isinstance(b,tk.Button) and b.cget('text')=='Сохранить JSON')
        self.focus_advanced_pack=[(w,w.pack_info()) for w in self.focus_advanced]
        self.focus_arena_button=self.button(bar,'Все инструменты',self.toggle_arena_archive);self.focus_arena_button.pack(side='right',padx=4)
        self.update_arena_archive()
    def toggle_arena_archive(self):
        self.focus_full_arena=not self.focus_full_arena
        self.update_arena_archive()
    def update_arena_archive(self):
        if self.focus_full_arena:
            if not self.focus_domain.winfo_manager():self.focus_domain.pack(side='left',before=self.arena_group_box,padx=4)
        else:
            self.focus_domain.pack_forget()
            self.arena_domain_var.set('Dota 2')
        for w,opts in self.focus_advanced_pack:
            if self.focus_full_arena and not w.winfo_manager():w.pack(**opts)
            elif not self.focus_full_arena:w.pack_forget()
        self.arena_tree.configure(displaycolumns=('#all',) if self.focus_full_arena else ('name',))
        self.focus_arena_button.configure(text='Только основные' if self.focus_full_arena else 'Все инструменты')
        self.arena_search.set('');self.arena_group.set('Все категории');self.arena_fav.set(False);self.refresh_arena()
    def arena_switch(self,*args):
        super().arena_switch(*args)
        self.arena_heading.configure(text='Dota 2' if self.arena_domain=='Dota 2' else 'Дополнительные инструменты')
    def refresh_arena(self):
        if self.arena_refresh_after is not None:self.root.after_cancel(self.arena_refresh_after);self.arena_refresh_after=None
        prefix='D' if self.arena_domain_var.get()=='Dota 2' else 'G';q=self.arena_search.get().casefold().split();cat=self.arena_group.get();fav=a.favorites()
        allowed=[t for t in a.TOOLS.values() if t.id.startswith(prefix) and (self.focus_full_arena or t.id in DOTA_IDS)]
        tools=[t for t in allowed if (cat=='Все категории' or t.group==cat) and (not self.arena_fav.get() or t.id in fav) and all(x in (t.id+' '+t.title+' '+t.group+' '+t.description).casefold() for x in q)]
        self.sync_tree(self.arena_tree,[(t.id,(t.id,('★ ' if t.id in fav else '')+t.title)) for t in tools]);self.arena_count.configure(text=f'{len(tools)} / {len(allowed)} • '+('Все инструменты' if self.focus_full_arena else 'Основные'))
        if not tools:self.arena_title.configure(text='Нет совпадений');self.arena_tool=None;self.arena_selected='';return
        if not self.arena_tree.selection():self.arena_tree.selection_set(tools[0].id)
        self.select_arena()
    def open_arena_tool(self,k=None):
        self.navigate('ARENA')
        if k in a.TOOLS:
            if k not in DOTA_IDS and not self.focus_full_arena:
                self.focus_full_arena=True;self.update_arena_archive()
            return super().open_arena_tool(k)
    def palette(self):
        w=tk.Toplevel(self.root);w.title('ULTRON • Быстрый поиск');w.geometry('510x450');w.configure(bg=u.PANEL);w.transient(self.root)
        q=tk.StringVar();entry=ttk.Entry(w,textvariable=q);entry.pack(fill='x',padx=12,pady=12);box=tk.Listbox(w,bg='#0d1017',fg=u.TEXT,selectbackground='#402729',font=(u.FONT,11),relief='flat');box.pack(fill='both',expand=True,padx=12,pady=(0,8));rows=[]
        full=tk.BooleanVar(value=False);ttk.Checkbutton(w,text='Искать также в архиве',variable=full).pack(anchor='w',padx=12)
        def refresh(*args):
            text=q.get().casefold().strip();words=text.split();pages=MAIN+EXTRA+(ARCHIVE if full.get() else ())
            rows[:]=[(title,lambda k=k:self.navigate(k)) for k,title in pages if text in title.casefold()]
            if text:
                rows.extend((t.title,lambda k=t.id:self.open_arena_tool(k)) for t in a.TOOLS.values() if (full.get() or t.id in DOTA_IDS) and all(x in (t.id+' '+t.title+' '+t.group+' '+('Dota 2' if t.id.startswith('D') else '')).casefold() for x in words))
                if full.get():rows.extend((t.id+'  '+t.title,lambda k=t.id:self.open_forge_tool(k)) for t in f.filtered(text)[:50])
            box.delete(0,'end')
            for title,fn in rows:box.insert('end',title)
            if rows:box.selection_set(0)
        def run(event=None):
            if box.curselection():fn=rows[box.curselection()[0]][1];w.destroy();fn()
        q.trace_add('write',refresh);full.trace_add('write',refresh);entry.bind('<Return>',run);box.bind('<Double-1>',run);box.bind('<Return>',run);w.bind('<Escape>',lambda e:(w.destroy(),'break')[1]);self.primary(w,'Открыть',run).pack(fill='x',padx=12,pady=12);refresh();entry.focus_set()
