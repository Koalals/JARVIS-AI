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
        self.label('Один интерфейс: быстрые биты, нейромузыка и проекты FL Studio.',10,old.MUTED,False,p).pack(anchor='w',padx=14,pady=(2,6))
        cfg=tk.Frame(p,bg=old.PANEL);cfg.pack(fill='x',padx=12,pady=3)
        self.music_fields={}
        def field(parent,name,default,choices=None,width=11):
            f=tk.Frame(parent,bg=old.PANEL);f.pack(side='left',padx=(0,9),fill='x',expand=True);self.label(name,9,old.MUTED,False,f).pack(anchor='w');v=tk.StringVar(value=default);self.music_fields[name]=v
            w=ttk.Combobox(f,textvariable=v,values=choices,state='readonly',width=width,style='Music.TCombobox') if choices else ttk.Entry(f,textvariable=v,width=width)
            w.pack(fill='x',ipady=2);return w
        genre=field(cfg,'Жанр','Drill',tuple(GENRES),10)
        field(cfg,'BPM','142',None,5);field(cfg,'Длительность','8 тактов',tuple(music.LENGTHS),11);field(cfg,'Настроение','Мрачное',tuple(MOODS),11);field(cfg,'Режим','Авто',music.MODES,22)
        genre.bind('<<ComboboxSelected>>',lambda e:self.music_fields['BPM'].set(str(beats.GENRES[GENRES[self.music_fields['Жанр'].get()]])))
        self.label('Описание музыки (необязательно; для ACE-Step лучше на английском)',9,old.MUTED,False,p).pack(anchor='w',padx=14,pady=(7,2))
        self.music_prompt=tk.Text(p,height=2,bg='#071726',fg=old.WHITE,insertbackground=old.CYAN,font=(old.FONT,10),wrap='word',relief='flat',highlightbackground=old.EDGE,highlightthickness=1);self.music_prompt.pack(fill='x',padx=12)
        self.music_settings={'key':tk.StringVar(value='D#'),'kit':tk.StringVar(value='Все звуки'),'swing':tk.StringVar(value='12'),'seed':tk.StringVar(value=''),'engine':tk.StringVar(value='2'),'category':tk.StringVar(value='auto'),'split':tk.BooleanVar(value=m.get_setting('neural_split','1')=='1'),'auto':tk.BooleanVar(value=m.get_setting('neural_open','0')=='1'),'notes':tk.BooleanVar(value=True)}
        bar=self.toolbar(p)
        b=self.button(bar,'▶  СОЗДАТЬ БИТ',self.create_music);b.configure(bg='#12627b',fg='white',font=(old.FONT,11,'bold'),padx=12);b.pack(side='left',padx=2)
        self.button(bar,'Новая вариация',lambda:self.create_music(True)).pack(side='left',padx=3)
        self.button(bar,'Настройки музыки',self.music_options).pack(side='right',padx=3)
        self.button(bar,'+ Сэмплы',self.music_import).pack(side='right',padx=3)
        self.label('БИБЛИОТЕКА БИТОВ',10,old.CYAN,True,p).pack(anchor='w',padx=14,pady=(2,0))
        self.beat_tree=self.listbox(p,('Название','Движок','BPM','Длина','FLP'),(280,105,60,65,60));self.beat_tree.configure(height=4)
        self.beat_tree.bind('<Double-1>',lambda e:self.flp_selected())
        bar=self.toolbar(p)
        for title,fn in [('▶ Слушать',self.preview_beat),('Стоп',self.stop_preview),('Открыть FLP',self.flp_selected),('Папка',self.open_beat),('Обновить',self.refresh_beats)]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.button(bar,'Другие действия ▾',self.music_actions).pack(side='right',padx=2)
        # Compact log; use existing async job runner.
        self.beat_output=self.textarea(p,False,3);self.output(self.beat_output,'Готово. Для короткого бита выбери жанр и нажми «Создать бит». Авто использует MIDI-GPT при наличии пакета, иначе Sound Engine. Описание и длинные треки требуют ACE-Step. FLP: нужен DawVert.')
        self.refresh_beats()
    def create_music(self,variation=False):
        f={k:v.get() for k,v in self.music_fields.items()};s={k:v.get() for k,v in self.music_settings.items()};prompt=self.music_prompt.get('1.0','end-1c')
        if variation:self.music_settings['seed'].set('');s['seed']=''
        kwargs=dict(mode=f['Режим'],genre=GENRES[f['Жанр']],bpm=f['BPM'],key=s['key'],length=f['Длительность'],prompt=prompt,mood=MOODS[f['Настроение']],kit=KITS[s['kit']],swing=s['swing'],seed=s['seed'],split=s['split'],auto_open=s['auto'],engine=int(s['engine']),export_notes=s['notes'])
        self.run_job(lambda event:music.create(cancel=event,**kwargs),self.beat_output,ai=True)
    def refresh_beats(self):
        items=music.list_music();self.beat_paths={str(r['folder']):r['folder'] for r in items};self.music_meta={str(r['folder']):r for r in items}
        self.sync_tree(self.beat_tree,[(str(r['folder']),(r['folder'].name,r['engine'],r['bpm'],r['length'],r['project'])) for r in items])
    def selected_beat(self):
        chosen=self.beat_tree.selection();return self.beat_paths.get(chosen[0]) if chosen else None
    def music_import(self):
        folder=filedialog.askdirectory(parent=self.root,title='Выбери папку WAV Drum Kit')
        if folder:
            cat=self.music_settings['category'].get();self.run_job(lambda e:beats.sound.import_kit(folder,e,cat),self.beat_output)
    def music_options(self):
        if getattr(self,'music_dialog',None) and self.music_dialog.winfo_exists():self.music_dialog.lift();return
        w=tk.Toplevel(self.root);self.music_dialog=w;w.title('Настройки музыки');w.configure(bg=old.PANEL);w.transient(self.root);w.resizable(True,False);w.geometry('560x460');s=self.music_settings
        self.label('Расширенные настройки',17,old.CYAN,True,w).pack(anchor='w',padx=14,pady=10)
        frame=tk.Frame(w,bg=old.PANEL);frame.pack(fill='x',padx=14);frame.columnconfigure(1,weight=1)
        for i,(k,title,choices) in enumerate([('key','Тональность',tuple(beats.KEYS)),('kit','Библиотека сэмплов',tuple(KITS)),('swing','Swing, %',None),('seed','Seed (пусто = случайный)',None),('engine','Sound Engine',('2','1')),('category','Категория импорта WAV',('auto','kick','snare','hihat'))]):
            self.label(title,10,old.WHITE,False,frame).grid(row=i,column=0,sticky='w',pady=4);wd=ttk.Combobox(frame,textvariable=s[k],values=choices,state='readonly',style='Music.TCombobox') if choices else ttk.Entry(frame,textvariable=s[k]);wd.grid(row=i,column=1,sticky='ew',padx=(14,0),pady=4)
        for k,title,setting in [('split','Разделять нейротрек на дорожки (Demucs)','neural_split'),('auto','Открывать новый FLP после создания (сохрани текущий проект)','neural_open'),('notes','Создавать также FLP с MIDI-нотами',None)]:
            cb=tk.Checkbutton(w,text=title,variable=s[k],bg=old.PANEL,fg=old.WHITE,activebackground=old.PANEL,activeforeground=old.CYAN,selectcolor=old.CARD,command=(lambda v=s[k],name=setting:m.set_setting(name,'1' if v.get() else '0')) if setting else None);cb.pack(anchor='w',padx=14,pady=2)
        bar=self.toolbar(w)
        for title,fn in [('Статус моделей',lambda:self.run_job(lambda e:neural.status(),self.beat_output)),('Установить модели',lambda:self.launch_setup(False)),('Запустить ACE-Step',lambda:self.launch_setup(True))]:self.button(bar,title,fn).pack(side='left',padx=2)
        bar=self.toolbar(w);self.button(bar,'Указать FL64.exe',self.configure_fl).pack(side='left',padx=2);self.button(bar,'Установить Git',self.install_music_git).pack(side='left',padx=2);self.button(bar,'Готово',w.destroy).pack(side='right')
        self.label('Для установки: Git, Python 3.11 x64, интернет. Модели не загружаются автоматически.',9,old.MUTED,False,w,wraplength=520,justify='left').pack(anchor='w',padx=14)
    def install_music_git(self):
        if shutil.which('git'):
            messagebox.showinfo('Git','Git уже доступен. Можно устанавливать модели.',parent=self.root);return
        winget=shutil.which('winget') if os.name=='nt' else None
        if not winget:
            messagebox.showinfo('Git','Установи Git с официального сайта https://git-scm.com/install/windows и перезапусти JARVIS.',parent=self.root);return
        if messagebox.askyesno('Git','Запустить официальный установщик Git через Windows Package Manager? После установки перезапусти JARVIS.',parent=self.root,default='no'):
            self.action(lambda:subprocess.Popen([winget,'install','--id','Git.Git','-e','--source','winget'],creationflags=subprocess.CREATE_NEW_CONSOLE,shell=False))
    def launch_setup(self,start):
        if os.name!='nt':messagebox.showinfo('Модели','Установщик предназначен для Windows.',parent=self.root);return
        if not start and not shutil.which('git'):
            messagebox.showwarning('Git не найден','Нажми «Установить Git» в настройках музыки, затем перезапусти JARVIS и снова нажми «Установить модели».',parent=self.root);return
        if not messagebox.askyesno('Музыкальные модели','Запустить ACE-Step в отдельной консоли?' if start else 'Открыть установщик музыкальных моделей? Загрузка выполняется после выбора и подтверждения в консоли.',parent=self.root,default='no'):return
        args=[sys.executable,str(neural.ROOT/'setup_neural_models.py'),'--project',str(neural.ROOT)]+(['--start-ace'] if start else [])
        self.action(lambda:subprocess.Popen(args,cwd=str(neural.ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE,shell=False))
    def flp_selected(self,mode='audio'):
        folder=self.selected_beat()
        if not folder:messagebox.showinfo('FL Studio','Выбери бит из библиотеки.',parent=self.root);return
        r=self.music_meta[str(folder)];bpm=r['bpm'];self.run_job(lambda e:neural.export_report(folder,bpm,e,True,mode),self.beat_output)
    def load_recipe(self):
        p=self.selected_beat()
        if not p:return
        r=self.music_meta[str(p)];cfg=r['config'];f=self.music_fields;s=self.music_settings
        f['BPM'].set(str(r['bpm']));f['Режим'].set(music.MODES[3] if r['engine']=='ACE-Step' else music.MODES[2] if r['engine']=='MIDI-GPT' else music.MODES[1]);self.music_prompt.delete('1.0','end')
        if r['engine']=='ACE-Step':
            length=min(('30 секунд','1 минута','2 минуты','3 минуты'),key=lambda k:abs(music.LENGTHS[k]-float(cfg['seconds'])));f['Длительность'].set(length);self.music_prompt.insert('1.0',cfg.get('prompt','')[:750]);return
        f['Жанр'].set(next(k for k,v in GENRES.items() if v==cfg['genre']));f['Длительность'].set(next(k for k,v in music.LENGTHS.items() if v==cfg['bars']));f['Настроение'].set(next(k for k,v in MOODS.items() if v==cfg['mood']));s['key'].set(cfg['key']);s['swing'].set(str(cfg['swing']));s['kit'].set(next(k for k,v in KITS.items() if v==cfg['kit']));s['seed'].set(str(cfg['seed']));s['engine'].set(str(cfg['engine']))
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
        for title,fn in [('Загрузить настройки выбранного бита',self.load_recipe),('Открыть FLP с нотами',lambda:self.flp_selected('midi')),('Собрать FLP из папки',self.music_export_folder),('Собрать MIDI-проект из папки',lambda:self.music_export_folder('midi')),('Скрипты Piano Roll',self.install_fl_scripts),('Открыть FL Studio',lambda:self.action(lambda:self.output(self.beat_output,beats.launch_fl()))),('Количество сэмплов',bank)]:menu.add_command(label=title,command=fn)
        menu.tk_popup(self.root.winfo_pointerx(),self.root.winfo_pointery())
