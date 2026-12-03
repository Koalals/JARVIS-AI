"""Simple persistent music page; one library and one generation action."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path
import os, sys, json, shutil, subprocess
import mark3_ui as old
import mark4_services as m
import mark5_beats as beats
import mark5_neural as neural
import music_unified as music
import ace_only

GENRES={'Trap':'trap','Drill':'drill','Boom Bap':'boom bap','Lo-Fi':'lofi','House':'house','Phonk':'phonk'}
MOODS={'Любое':'auto','Мрачное':'dark','Мелодичное':'melodic','Агрессивное':'aggressive','Спокойное':'chill'}
KITS={'Все звуки':'auto','Встроенные':'builtin','Свои ударные':'user'}

class MusicUI:
    def sidebar_ui(self):
        p=self.sidebar
        self.label('J.A.R.V.I.S.',18,old.CYAN,True,p).pack(anchor='w',padx=14,pady=(15,2))
        self.label('MARK V / NEXUS',9,old.MUTED,False,p).pack(anchor='w',padx=14,pady=(0,16))
        for name,title,fn in [('COMMAND CENTER','Главная',lambda:self.navigate('COMMAND CENTER')),('BEAT STUDIO','♫   Создание битов',lambda:self.open_nexus('Beat Studio')),('CONVERSATIONS','Диалог',lambda:self.navigate('CONVERSATIONS')),('TASKS','Задачи',lambda:self.navigate('TASKS')),('TOOLS','Протоколы',lambda:self.navigate('TOOLS')),('NEXUS','Инструменты',lambda:self.open_nexus())]:
            b=self.button(p,title,fn,anchor='w',padx=12);b.pack(fill='x',padx=8,pady=3);self.nav[name]=b
        self.nav['COMMAND CENTER'].configure(bg='#15465e',fg=old.CYAN)
        self.button(p,'Все разделы  ▾',self.more_pages,anchor='w',padx=12).pack(fill='x',padx=8,pady=3)
        v=self.panel_card(p,'ГОЛОСОВОЕ УПРАВЛЕНИЕ');v.master.pack(side='bottom',fill='x',padx=8,pady=8)
        self.voice_state=self.label('Подключение…',9,old.MUTED,False,v,wraplength=160);self.voice_state.pack(fill='x')
        self.wave=tk.Canvas(v,bg=old.PANEL,width=1,height=34,highlightthickness=0);self.wave.pack(fill='x')
        self.mic=self.button(v,'Слушать',self.j.listen);self.mic.pack(fill='x',pady=4)
        self.focus_btn=self.button(v,'Тихий режим',self.toggle_focus);self.focus_btn.pack(fill='x')
    def more_pages(self):
        menu=tk.Menu(self.root,tearoff=False)
        for key,title in [('AI CORE','Модели и настройки'),('AGENTS','Агенты'),('CALENDAR','Календарь'),('MEMORY','Память'),('KNOWLEDGE','База знаний'),('WORKFLOWS','Сценарии')]:menu.add_command(label=title,command=lambda k=key:self.navigate(k))
        menu.tk_popup(self.sidebar.winfo_rootx()+15,self.sidebar.winfo_rooty()+250)
    def home_ui(self):
        # Original telemetry callbacks still own these fields; less-used panels are reachable via the menu.
        h=self.home;h.columnconfigure(0,weight=1);h.columnconfigure(1,weight=1);h.rowconfigure(1,weight=3);h.rowconfigure(2,weight=2)
        intro=tk.Frame(h,bg=old.BG);intro.grid(row=0,column=0,columnspan=2,sticky='ew',padx=8,pady=8)
        self.label('Центр управления',22,old.WHITE,True,intro).pack(anchor='w')
        self.label('Выбери задачу или скажи Джарвису, что нужно сделать.',10,old.MUTED,False,intro).pack(anchor='w',pady=(4,0))
        core=self.panel_card(h,'JARVIS / СОСТОЯНИЕ',1,0);self.canvas=tk.Canvas(core,bg='#071726',width=1,height=1,highlightthickness=0);self.canvas.pack(fill='both',expand=True)
        self.overview={}
        status=tk.Frame(core,bg=old.PANEL);status.pack(fill='x')
        for i,(key,title) in enumerate([('core','Ядро'),('voice','Голос'),('llm','Ollama')]):
            f=tk.Frame(status,bg=old.PANEL);f.pack(side='left',fill='x',expand=True);self.label(title,9,old.MUTED,False,f).pack();self.overview[key]=self.label('—',10,old.CYAN,True,f);self.overview[key].pack()
        hidden=tk.Frame(h,bg=old.PANEL)
        for k in ('memory','agents','system'):self.overview[k]=self.label('—',9,old.CYAN,False,hidden)
        self.provider_labels={k:self.label('—',9,old.MUTED,False,hidden) for k in ('ollama','fast','reason','code','vision','cloud')}
        self.agent_labels={k:self.label('—',9,old.MUTED,False,hidden) for k in ('CODING','RESEARCH','TASK','MEMORY','SYSTEM')}
        self.memcanvas=tk.Canvas(hidden);self.memtext=self.label('—',9,old.MUTED,False,hidden)
        quick=self.panel_card(h,'БЫСТРЫЕ ДЕЙСТВИЯ',1,1)
        for title,desc,fn in [('♫  Создать бит','Музыка, сэмплы и проект FL Studio',lambda:self.open_nexus('Beat Studio')),('Задать вопрос','Открыть строку команды',self.ask_research),('Новая задача','Запланировать работу',self.new_task),('Анализ экрана','Локальная модель зрения',self.vision)]:
            f=tk.Frame(quick,bg=old.CARD);f.pack(fill='both',expand=True,pady=3);self.button(f,title,fn,anchor='w',padx=10).pack(fill='x');self.label(desc,9,old.MUTED,False,f).pack(anchor='w',padx=10,pady=(0,3))
        today=self.panel_card(h,'ЗАДАЧИ НА СЕГОДНЯ',2,0);self.timeline=[]
        for _ in range(3):
            l=self.label('—',9,old.WHITE,False,today,anchor='w',justify='left',wraplength=310);l.pack(fill='both',expand=True);self.timeline.append(l)
        self.button(today,'Календарь',lambda:self.navigate('CALENDAR')).pack(fill='x')
        syscard=self.panel_card(h,'СОСТОЯНИЕ КОМПЬЮТЕРА',2,1);self.gauges=tk.Canvas(syscard,bg=old.PANEL,width=1,height=1,highlightthickness=0);self.gauges.pack(fill='both',expand=True);self.temps=self.label('CPU —  GPU —',9,old.MUTED,False,syscard);self.temps.pack(fill='x')
        self.feed_labels=[self.label('—',9,old.MUTED,False,hidden) for _ in range(5)]
    def draw_memory(self):
        pass # Memory has its own existing page.
    def beat_tab(self,p):
        head=tk.Frame(p,bg=old.PANEL);head.pack(fill='x',padx=14,pady=(10,0));self.label('Создание битов',21,old.WHITE,True,head).pack(side='left');tk.Label(head,textvariable=self.nexus_status,bg=old.PANEL,fg=old.GREEN,font=(old.FONT,9)).pack(side='right')
        style=ttk.Style(self.root);style.configure('Music.TCombobox',fieldbackground='#0d2537',foreground=old.WHITE,background=old.CARD,arrowcolor=old.CYAN);style.map('Music.TCombobox',fieldbackground=[('readonly','#0d2537')],foreground=[('readonly',old.WHITE)],selectbackground=[('readonly','#0d2537')],selectforeground=[('readonly',old.WHITE)])
        self.label('Единственный музыкальный ИИ: ACE-Step 1.5 • WAV и проект FL Studio.',10,old.MUTED,False,p).pack(anchor='w',padx=14,pady=(2,6))
        cfg=tk.Frame(p,bg=old.PANEL);cfg.pack(fill='x',padx=12,pady=3)
        self.music_fields={}
        def field(parent,name,default,choices=None,width=11):
            f=tk.Frame(parent,bg=old.PANEL);f.pack(side='left',padx=(0,9),fill='x',expand=True);self.label(name,9,old.MUTED,False,f).pack(anchor='w');v=tk.StringVar(value=default);self.music_fields[name]=v
            w=ttk.Combobox(f,textvariable=v,values=choices,state='readonly',width=width,style='Music.TCombobox') if choices else ttk.Entry(f,textvariable=v,width=width)
            w.pack(fill='x',ipady=2);return w
        genre=field(cfg,'Жанр','Drill',tuple(GENRES),10)
        field(cfg,'BPM','142',None,5);field(cfg,'Длительность','15 секунд',tuple(music.LENGTHS),11);field(cfg,'Настроение','Мрачное',tuple(MOODS),11)
        genre.bind('<<ComboboxSelected>>',lambda e:self.music_fields['BPM'].set(str(beats.GENRES[GENRES[self.music_fields['Жанр'].get()]])))
        self.label('Описание музыки (необязательно; для ACE-Step лучше на английском)',9,old.MUTED,False,p).pack(anchor='w',padx=14,pady=(7,2))
        self.music_prompt=tk.Text(p,height=2,bg='#071726',fg=old.WHITE,insertbackground=old.CYAN,font=(old.FONT,10),wrap='word',relief='flat',highlightbackground=old.EDGE,highlightthickness=1);self.music_prompt.pack(fill='x',padx=12)
        self.music_settings={'key':tk.StringVar(value='D#'),'auto':tk.BooleanVar(value=m.get_setting('neural_open','0')=='1')}
        bar=self.toolbar(p)
        b=self.button(bar,'▶  СОЗДАТЬ БИТ',self.create_music);b.configure(bg='#12627b',fg='white',font=(old.FONT,11,'bold'),padx=12);b.pack(side='left',padx=2)
        self.button(bar,'Новая вариация',lambda:self.create_music(True)).pack(side='left',padx=3)
        self.button(bar,'Настройки музыки',self.music_options).pack(side='right',padx=3)
        self.button(bar,'Установить ИИ',lambda:self.launch_setup(False)).pack(side='right',padx=3)
        self.button(bar,'Восстановить бит',self.recover_music).pack(side='right',padx=3)
        self.button(bar,'Проверить ИИ',lambda:self.run_job(lambda e:ace_only.status(),self.beat_output)).pack(side='right',padx=3)
        self.label('БИБЛИОТЕКА БИТОВ',10,old.CYAN,True,p).pack(anchor='w',padx=14,pady=(2,0))
        self.beat_tree=self.listbox(p,('Название','Движок','BPM','Длина','FLP'),(280,105,60,65,60));self.beat_tree.configure(height=4)
        self.beat_tree.bind('<Double-1>',lambda e:self.flp_selected())
        bar=self.toolbar(p)
        for title,fn in [('▶ Слушать',self.preview_beat),('Стоп',self.stop_preview),('Открыть FLP',self.flp_selected),('Папка',self.open_beat),('Обновить',self.refresh_beats)]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.button(bar,'Другие действия ▾',self.music_actions).pack(side='right',padx=2)
        # Compact log; use existing async job runner.
        self.beat_output=self.textarea(p,False,3);self.output(self.beat_output,'Создаёт музыку только ACE-Step. Если ИИ ещё не установлен, нажми «Установить ИИ». Для быстрого эскиза выбери 10–15 секунд. После генерации: WAV PCM16, FLP и время этапов. Для старого бита с ошибкой нажми «Восстановить бит».')
        self.refresh_beats()
    def create_music(self,variation=False):
        f={k:v.get() for k,v in self.music_fields.items()};s={k:v.get() for k,v in self.music_settings.items()};prompt=self.music_prompt.get('1.0','end-1c')
        kwargs=dict(mode=music.MODES[0],genre=GENRES[f['Жанр']],bpm=f['BPM'],key=s['key'],length=f['Длительность'],prompt=prompt,mood=MOODS[f['Настроение']],auto_open=s['auto'])
        self.run_job(lambda event:music.create(cancel=event,**kwargs),self.beat_output,ai=True)
    def recover_music(self):
        folder=filedialog.askdirectory(parent=self.root,title='Выбери папку нейробита с mix.wav',initialdir=str(neural.LIBRARY if neural.LIBRARY.exists() else neural.ROOT))
        if not folder:return
        p=Path(folder);bpm=None
        for name in ('neural.json','request.json'):
            try:
                cfg=json.loads((p/name).read_text(encoding='utf-8'));bpm=int(cfg['bpm']);break
            except (OSError,ValueError,KeyError,TypeError):pass
        if bpm is None or not 30<=bpm<=300:
            bpm=simpledialog.askinteger('Восстановить бит','Исходный темп BPM?',initialvalue=140,minvalue=30,maxvalue=300,parent=self.root)
            if bpm is None:return
        auto=self.music_settings['auto'].get()
        self.run_job(lambda e:neural.recover_beat(p,bpm,e,auto),self.beat_output)
    def refresh_beats(self):
        items=music.list_music();self.beat_paths={str(r['folder']):r['folder'] for r in items};self.music_meta={str(r['folder']):r for r in items}
        self.sync_tree(self.beat_tree,[(str(r['folder']),(r['folder'].name,r['engine'],r['bpm'],r['length'],r['project'])) for r in items])
    def selected_beat(self):
        chosen=self.beat_tree.selection();return self.beat_paths.get(chosen[0]) if chosen else None
    def music_options(self):
        if getattr(self,'music_dialog',None) and self.music_dialog.winfo_exists():self.music_dialog.lift();return
        w=tk.Toplevel(self.root);self.music_dialog=w;w.title('Настройки музыки — ACE-Step');w.configure(bg=old.PANEL);w.transient(self.root);w.geometry('550x250');s=self.music_settings
        self.label('ACE-Step 1.5',17,old.CYAN,True,w).pack(anchor='w',padx=14,pady=10)
        self.label('Один генератор. Случайный Seed при каждом запуске.',10,old.MUTED,False,w).pack(anchor='w',padx=14)
        bar=self.toolbar(w);self.label('Тональность',10,old.WHITE,False,bar).pack(side='left');ttk.Combobox(bar,textvariable=s['key'],values=tuple(beats.KEYS),state='readonly',width=10).pack(side='left',padx=8)
        tk.Checkbutton(w,text='Открывать FLP после создания (сохрани текущий проект)',variable=s['auto'],bg=old.PANEL,fg=old.WHITE,activebackground=old.PANEL,activeforeground=old.CYAN,selectcolor=old.CARD,command=lambda:m.set_setting('neural_open','1' if s['auto'].get() else '0')).pack(anchor='w',padx=14,pady=4)
        bar=self.toolbar(w)
        for title,fn in [('Установить ИИ',lambda:self.launch_setup(False)),('Запустить ИИ',lambda:self.run_job(lambda e:(ace_only.ensure_server(e),ace_only.status())[1],self.beat_output)),('Указать FL64.exe',self.configure_fl),('Готово',w.destroy)]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.label('FLP содержит аудио, а не MIDI-ноты. Старые биты остаются в библиотеке.',9,old.MUTED,False,w,wraplength=510,justify='left').pack(anchor='w',padx=14)
    def launch_setup(self,start):
        if os.name!='nt':messagebox.showinfo('ACE-Step','Установщик предназначен для Windows.',parent=self.root);return
        if start:self.run_job(lambda e:(ace_only.ensure_server(e),ace_only.status())[1],self.beat_output);return
        if not messagebox.askyesno('ACE-Step','Установить единственный музыкальный ИИ? Потребуются интернет и свободное место. Уже установленные файлы будут использованы повторно.',parent=self.root,default='no'):return
        self.action(lambda:subprocess.Popen([sys.executable,str(neural.ROOT/'ace_only.py'),'--install'],cwd=str(neural.ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE,shell=False))
    def flp_selected(self,mode='audio'):
        folder=self.selected_beat()
        if not folder:messagebox.showinfo('FL Studio','Выбери бит из библиотеки.',parent=self.root);return
        r=self.music_meta[str(folder)];bpm=r['bpm'];self.run_job(lambda e:neural.export_report(folder,bpm,e,True,mode),self.beat_output)
    def load_recipe(self):
        p=self.selected_beat()
        if not p:return
        r=self.music_meta[str(p)];cfg=r['config'];f=self.music_fields;s=self.music_settings
        f['BPM'].set(str(r['bpm']));self.music_prompt.delete('1.0','end')
        if r['engine']=='ACE-Step':
            length=min(('10 секунд','15 секунд','30 секунд','1 минута','2 минуты','3 минуты'),key=lambda k:abs(music.LENGTHS[k]-float(cfg['seconds'])));f['Длительность'].set(length);self.music_prompt.insert('1.0',cfg.get('prompt','')[:750]);return
        f['Жанр'].set(next((k for k,v in GENRES.items() if v==cfg['genre']),'Drill'));f['Длительность'].set(next((k for k,v in music.LENGTHS.items() if v==cfg['bars']),'30 секунд'));f['Настроение'].set(next((k for k,v in MOODS.items() if v==cfg['mood']),'Любое'));s['key'].set(cfg['key'])
    def music_export_folder(self,mode='audio'):
        folder=filedialog.askdirectory(parent=self.root,title='Выбери папку бита с WAV / MIDI')
        if not folder:return
        p=Path(folder)
        try:meta=p/('recipe.json' if (p/'recipe.json').exists() else 'neural.json');bpm=int(json.loads(meta.read_text(encoding='utf-8'))['bpm'])
        except (OSError,ValueError,KeyError):
            bpm=simpledialog.askinteger('FL Studio','Темп BPM?',initialvalue=140,minvalue=30,maxvalue=300,parent=self.root)
            if bpm is None:return
        self.run_job(lambda e:neural.export_report(p,bpm,e,False,mode),self.beat_output)
    def music_actions(self):
        menu=tk.Menu(self.root,tearoff=False)
        def bank():
            c=beats.sound.counts();self.output(self.beat_output,'Сэмплы: '+str(sum(x['builtin'] for x in c.values()))+' встроенных, '+str(sum(x['user'] for x in c.values()))+' своих.\n'+' / '.join(f"{p}: {x['builtin']}+{x['user']}" for p,x in c.items()))
        for title,fn in [('Загрузить настройки выбранного бита',self.load_recipe),('Открыть FLP с нотами',lambda:self.flp_selected('midi')),('Собрать FLP из папки',self.music_export_folder),('Собрать MIDI-проект из папки',lambda:self.music_export_folder('midi')),('Скрипты Piano Roll',self.install_fl_scripts),('Открыть FL Studio',lambda:self.action(lambda:self.output(self.beat_output,beats.launch_fl()))),('Количество старых сэмплов',bank)]:menu.add_command(label=title,command=fn)
        menu.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
