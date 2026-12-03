"""MARK III command center. Original MARK II engine + preserved UI settings and services."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import threading, queue, time, math, os, logging
from datetime import datetime, date, timedelta
from collections import deque
from pathlib import Path
import mark2_services as svc
import mark3_data as data
from mark2_ui import Dashboard as LegacyDashboard

BG='#050e1b'; PANEL='#0a1a2b'; CARD='#0c2437'; EDGE='#16455d'; CYAN='#43d8f6'; WHITE='#def5ff'; MUTED='#83a8bd'; GREEN='#4ee5bb'; GOLD='#f4c778'; PURPLE='#a8a2ff'; RED='#ff8b92'
FONT='Segoe UI'; LOG=logging.getLogger('mark3')

class Dashboard(LegacyDashboard):
    def __init__(self,j):
        self.j=j;self.root=j.root;self.q=queue.Queue(maxsize=64);self.history=deque(maxlen=150);self.metrics={};self.model='BASE';self.models=[];self.tray=None;self.tick=0;self.warned=False;self.last_health='';self.remote=None
        self.ollama=None;self.cfg=svc.config();self.snapshot={};self.memory_stats={};self.cpu_history=deque(maxlen=36);self.focus=False;self.page='COMMAND CENTER';self.session_commands=0;self.replies=0;self.notice_ids=set();self.feed=deque(maxlen=30);self.closing=False
        r=self.root;r.title('J.A.R.V.I.S. // MARK III — COMMAND CENTER');r.configure(bg=BG);r.resizable(True,True)
        sw,sh=r.winfo_screenwidth(),r.winfo_screenheight();r.geometry(f'{min(1560,max(1000,sw-65))}x{min(900,max(650,sh-100))}');r.minsize(1000,680)
        # Do not destroy original widgets; original engine still owns their Tk variables and callbacks.
        self.original=next(w for w in r.winfo_children() if w.winfo_manager()=='pack');self.original.pack_forget()
        self.shell=tk.Frame(r,bg=BG);self.shell.pack(fill='both',expand=True,padx=8,pady=8)
        self.shell.columnconfigure(1,weight=1);self.shell.rowconfigure(1,weight=1)
        self.sidebar=tk.Frame(self.shell,bg=PANEL,width=190,highlightthickness=1,highlightbackground=EDGE);self.sidebar.grid(row=0,column=0,rowspan=2,sticky='nsew',padx=(0,8));self.sidebar.pack_propagate(False);self.panel=self.sidebar
        self.header=tk.Frame(self.shell,bg=BG);self.header.grid(row=0,column=1,sticky='ew',pady=(0,8));self.header.columnconfigure(1,weight=1)
        self.system_label=self.label('●  ИНИЦИАЛИЗАЦИЯ',10,CYAN,True,self.header);self.system_label.grid(row=0,column=0,sticky='w',padx=8)
        self.clock=self.label('—',15,CYAN,True,self.header);self.clock.grid(row=0,column=1)
        self.button(self.header,'Настройки',self.settings_menu).grid(row=0,column=2,padx=3);self.button(self.header,'Трей',self.hide).grid(row=0,column=3,padx=3)
        self.body=tk.Frame(self.shell,bg=BG);self.body.grid(row=1,column=1,sticky='nsew');self.body.rowconfigure(0,weight=1);self.body.columnconfigure(0,weight=1)
        self.home=tk.Frame(self.body,bg=BG);self.home.grid(row=0,column=0,sticky='nsew');self.detail=tk.Frame(self.body,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        self.nav={};self.sidebar_ui();self.home_ui();self.footer_ui()
        self.root.bind('<Control-k>',lambda e:self.entry.focus_set());self.root.bind('<Escape>',lambda e:self.j.submit('хватит'));self.root.bind('<F11>',lambda e:self.root.attributes('-fullscreen',not self.root.attributes('-fullscreen')))
        self.root.bind('<F10>',lambda e:self.legacy_view());self.feed.appendleft(('СИСТЕМА','Command Center запущен'))
        threading.Thread(target=self.worker,daemon=True,name='Mark3 telemetry').start()
        self.remote=svc.Remote(j.closed,lambda s:self.post(('remote',s)),lambda:svc.stats_text(self.metrics));threading.Thread(target=self.remote.run,daemon=True,name='Mark3 remote').start()
        r.after(100,self.update)
    def label(self,text,size=10,color=WHITE,bold=False,parent=None,**kw):
        p=parent if parent is not None else self.panel
        return tk.Label(p,text=text,bg=p.cget('bg'),fg=color,font=(FONT,size,'bold' if bold else 'normal'),bd=0,**kw)
    def button(self,parent,text,command,**kw):
        return tk.Button(parent,text=text,command=command,bg=CARD,fg=WHITE,activebackground='#16425a',activeforeground=CYAN,relief='flat',bd=0,highlightthickness=0,pady=3,font=(FONT,9,'bold'),cursor='hand2',**kw)
    def panel_card(self,parent,title,row=None,col=None,span=1):
        f=tk.Frame(parent,bg=PANEL,highlightthickness=1,highlightbackground=EDGE)
        if row is not None:f.grid(row=row,column=col,columnspan=span,sticky='nsew',padx=3,pady=3)
        h=tk.Frame(f,bg='#102b40');h.pack(fill='x');self.label(title,8,'#a5e8fb',True,h).pack(side='left',padx=9,pady=5)
        b=tk.Frame(f,bg=PANEL);b.pack(fill='both',expand=True,padx=7,pady=6);return b
    def sidebar_ui(self):
        p=self.sidebar;self.label('◉  J.A.R.V.I.S.',18,CYAN,True,p).pack(anchor='w',padx=11,pady=(11,0));self.label('MARK III / ULTRON CORE',8,MUTED,False,p).pack(anchor='w',padx=13,pady=(0,12))
        for name,caption in [('COMMAND CENTER','◈   Command Center'),('AI CORE','◉   AI Core / модели'),('AGENTS','◇   Agents'),('TASKS','▤   Задачи'),('CALENDAR','▦   Календарь'),('MEMORY','▱   Память'),('CONVERSATIONS','▣   Диалоги'),('KNOWLEDGE','✧   База знаний'),('TOOLS','⚙   Tools & Skills'),('WORKFLOWS','↗   Workflows')]:
            b=self.button(p,caption,lambda n=name:self.navigate(n),anchor='w',padx=10);b.pack(fill='x',padx=7,pady=2);self.nav[name]=b
        self.nav['COMMAND CENTER'].configure(bg='#15465e',fg=CYAN)
        v=self.panel_card(p,'VOICE STATUS');v.master.pack(side='bottom',fill='x',padx=7,pady=7)
        self.voice_state=self.label('Подключение…',9,MUTED,False,v,wraplength=160);self.voice_state.pack(fill='x')
        self.wave=tk.Canvas(v,bg=PANEL,width=1,height=38,highlightthickness=0);self.wave.pack(fill='x')
        self.mic=self.button(v,'◉  Слушать',self.j.listen);self.mic.pack(fill='x',pady=3)
        self.focus_btn=self.button(v,'FOCUS MODE • OFF',self.toggle_focus);self.focus_btn.pack(fill='x',pady=(3,0))
    def home_ui(self):
        # Three horizontal bands, independent weights to mirror the reference.
        h=self.home;h.columnconfigure(0,weight=1);h.rowconfigure(0,weight=4,minsize=190);h.rowconfigure(1,weight=3,minsize=145);h.rowconfigure(2,weight=3,minsize=145)
        top=tk.Frame(h,bg=BG);top.grid(row=0,column=0,sticky='nsew');top.rowconfigure(0,weight=1)
        for i,w in enumerate((2,5,3)):top.columnconfigure(i,weight=w,uniform='top')
        core=self.panel_card(top,'AI CORE OVERVIEW',0,0);self.overview={}
        for key,title in [('core','AI CORE'),('memory','MEMORY'),('voice','VOICE'),('agents','MODULES'),('llm','OLLAMA'),('system','SYSTEM')]:
            row=tk.Frame(core,bg=CARD,highlightthickness=1,highlightbackground=EDGE);row.pack(fill='both',expand=True,pady=2);self.label(title,8,MUTED,True,row).pack(side='left',padx=6);v=self.label('—',8,CYAN,False,row);v.pack(side='right',padx=5);self.overview[key]=v
        globe=self.panel_card(top,'NEURAL CORE  /  REAL-TIME',0,1);self.canvas=tk.Canvas(globe,bg='#071726',width=1,height=1,highlightthickness=0);self.canvas.pack(fill='both',expand=True)
        feed=self.panel_card(top,'LIVE INTELLIGENCE FEED',0,2);self.feed_labels=[]
        for _ in range(5):
            l=self.label('—',9,WHITE,False,feed,anchor='w',justify='left',wraplength=230);l.pack(fill='both',expand=True,pady=0);self.feed_labels.append(l)
        self.button(feed,'История диалога  ›',lambda:self.navigate('CONVERSATIONS')).pack(fill='x')
        mid=tk.Frame(h,bg=BG);mid.grid(row=1,column=0,sticky='nsew');mid.rowconfigure(0,weight=1)
        for i,w in enumerate((5,3,2)):mid.columnconfigure(i,weight=w,uniform='mid')
        a=self.panel_card(mid,'ACTIVE MODULES / AGENTS',0,0);self.agent_labels={};self.agent_grid(a)
        t=self.panel_card(mid,'MISSION TIMELINE / TODAY',0,1);self.timeline=[]
        for _ in range(3):
            l=self.label('—',9,WHITE,False,t,anchor='w',justify='left',wraplength=230);l.pack(fill='both',expand=True);self.timeline.append(l)
        self.button(t,'Календарь  ›',lambda:self.navigate('CALENDAR')).pack(fill='x',pady=(3,0))
        q=self.panel_card(mid,'QUICK COMMANDS',0,2)
        for label,fn in [('+  Новая задача',self.new_task),('◉  Анализ экрана',self.vision),('↗  Протоколы',lambda:self.navigate('TOOLS')),('▤  Брифинг',lambda:self.submit('брифинг'))]:self.button(q,label,fn).pack(fill='both',expand=True,pady=2)
        low=tk.Frame(h,bg=BG);low.grid(row=2,column=0,sticky='nsew');low.rowconfigure(0,weight=1)
        for i,w in enumerate((4,3,4)):low.columnconfigure(i,weight=w,uniform='low')
        s=self.panel_card(low,'SYSTEM MONITOR',0,0);self.gauges=tk.Canvas(s,bg=PANEL,width=1,height=1,highlightthickness=0);self.gauges.pack(fill='both',expand=True);self.temps=self.label('CPU —   GPU —',8,MUTED,False,s);self.temps.pack(fill='x')
        m=self.panel_card(low,'MEMORY INSIGHTS',0,1);self.memcanvas=tk.Canvas(m,bg=PANEL,width=1,height=1,highlightthickness=0);self.memcanvas.pack(fill='both',expand=True);self.memtext=self.label('—',8,CYAN,False,m);self.memtext.pack(fill='x');self.button(m,'Память  ›',lambda:self.navigate('MEMORY')).pack(fill='x')
        p=self.panel_card(low,'LLM STATUS / PROVIDERS',0,2);self.provider_labels={}
        for i,(name,key) in enumerate([('Ollama','ollama'),('FAST','fast'),('REASON','reason'),('CODE','code'),('VISION','vision'),('Cloud API','cloud')]):
            f=tk.Frame(p,bg=CARD,highlightthickness=1,highlightbackground=EDGE);f.grid(row=i//2,column=i%2,sticky='nsew',padx=2,pady=2);self.label(name,8,WHITE,True,f).pack(anchor='w',padx=6);l=self.label('—',8,MUTED,False,f,anchor='w',width=1);l.pack(fill='x',padx=6);self.provider_labels[key]=l
        for i in range(2):p.columnconfigure(i,weight=1,uniform='provider')
        for i in range(3):p.rowconfigure(i,weight=1)
    def agent_grid(self,p,live=True):
        specs=[('CODING','Режим CODE',lambda:self.submit('режим программиста')),('RESEARCH','Вопрос нейросети',self.ask_research),('MEMORY','Локальная память',lambda:self.navigate('MEMORY')),('BROWSER','Opera GX / каталог',self.j.show_catalog),('TASK','Задачи и календарь',lambda:self.navigate('TASKS')),('SYSTEM','Диагностика ПК',lambda:self.submit('протокол страж'))]
        for i,(name,desc,fn) in enumerate(specs):
            f=tk.Frame(p,bg=CARD,highlightthickness=1,highlightbackground=EDGE);f.grid(row=i//3,column=i%3,sticky='nsew',padx=2,pady=2);self.button(f,'◇ '+name,fn,anchor='w').pack(fill='x');l=self.label(desc,8,MUTED,False,f,anchor='w');l.pack(fill='x',padx=5)
            if live:self.agent_labels[name]=l
        for i in range(3):p.columnconfigure(i,weight=1,uniform='agent')
        for i in range(2):p.rowconfigure(i,weight=1)
    def footer_ui(self):
        f=tk.Frame(self.shell,bg=PANEL,highlightthickness=1,highlightbackground=EDGE);f.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(8,0));f.columnconfigure(1,weight=1)
        self.net=self.label('LOCAL • —',9,MUTED,True,f);self.net.grid(row=0,column=0,padx=10)
        self.talk=self.label('◈  TALK TO JARVIS',12,CYAN,True,f);self.talk.grid(row=0,column=1,pady=(4,0));self.button(f,'ОСТАНОВИТЬ',lambda:self.j.submit('хватит')).grid(row=0,column=2,padx=7,pady=4)
        self.lastline=self.label('JARVIS  /  —',9,WHITE,False,f,anchor='w');self.lastline.grid(row=1,column=0,columnspan=3,sticky='ew',padx=10)
        line=tk.Frame(f,bg=PANEL);line.grid(row=2,column=0,columnspan=3,sticky='ew',padx=8,pady=(2,6));self.entry=tk.Entry(line,bg='#071826',fg=WHITE,insertbackground=CYAN,relief='flat',highlightthickness=1,highlightbackground=EDGE,font=(FONT,11));self.entry.pack(side='left',fill='x',expand=True,ipady=6);self.entry.bind('<Return>',self.send_entry);self.button(line,'Выполнить  ↵',self.send_entry).pack(side='left',padx=6);self.button(line,'Диалог',lambda:self.navigate('CONVERSATIONS')).pack(side='left')
    def submit(self,cmd):
        if self.j.busy and not self.j.listening:
            self.feed.appendleft(('СИСТЕМА','Джарвис занят. Сначала останови текущую команду.'));return
        self.j.submit(cmd)
    def send_entry(self,event=None):
        s=self.entry.get().strip()
        if not s:return
        from command_router import is_interrupt
        if self.j.busy and not self.j.listening and not is_interrupt(s):self.feed.appendleft(('СИСТЕМА','Джарвис занят; команда оставлена в строке.'));return
        self.entry.delete(0,'end');self.j.submit(s)
    def ask_research(self):
        self.entry.focus_set()
    def toggle_focus(self):
        self.focus=not self.focus;self.focus_btn.configure(text='FOCUS MODE • '+('ON' if self.focus else 'OFF'),fg=GREEN if self.focus else WHITE);self.feed.appendleft(('FOCUS','Тихий режим уведомлений '+('включён' if self.focus else 'выключен')))
    def settings_menu(self):
        self.navigate('AI CORE')
    def legacy_view(self):
        if self.shell.winfo_manager():self.shell.pack_forget();self.original.pack(fill='both',expand=True,padx=22,pady=18)
        else:self.original.pack_forget();self.shell.pack(fill='both',expand=True,padx=8,pady=8)
    def record(self,name,text):
        from jarvis_ai import SECRET
        s=str(text)
        if SECRET.search(s):s='[Скрыто: возможные конфиденциальные данные]'
        self.history.append((time.strftime('%H:%M:%S'),name,s[:4000]));self.replies+=name=='JARVIS';self.session_commands+=name!='JARVIS'
        if hasattr(self,'chatbox') and self.chatbox.winfo_exists():self.refresh_chat()
    def worker(self):
        count=0
        while not self.j.closed.is_set():
            try:
                d=svc.stats()
                try:
                    import psutil
                    d['disk']=round(psutil.disk_usage(str(svc.ROOT.anchor or '/')).percent)
                except Exception:d['disk']=None
                self.post(('metrics',d))
                self.post(('snapshot',data.snapshot()))
                if count%4==0:
                    try:self.post(('providers',(True,svc.tags())))
                    except Exception:self.post(('providers',(False,[])))
                    try:
                        with self.j.dialogue.memory.connect() as c:
                            n={k:c.execute('SELECT COUNT(*) FROM '+k).fetchone()[0] for k in ('facts','conversation','shortcuts')}
                        self.post(('memory',n))
                    except Exception:self.post(('memory',{}))
            except Exception:LOG.exception('Mark3 telemetry error')
            count+=1;self.j.closed.wait(2.5)
    def update(self):
        if self.j.closed.is_set():return
        for _ in range(64):
            try:k,d=self.q.get_nowait()
            except queue.Empty:break
            if k=='metrics':
                self.metrics=d;self.cfg=svc.config()
                if d.get('cpu') is not None:self.cpu_history.append(d['cpu'])
                hot=svc.config()['guardian'] and ((d.get('gpu_temp') or 0)>=88 or (d.get('cpu_temp') or 0)>=95)
                if hot and not self.warned:self.feed.appendleft(('GUARDIAN','Высокая температура • '+svc.stats_text(d)))
                self.warned=hot
            elif k=='providers':self.ollama,self.models=d
            elif k=='models':self.models=d
            elif k=='model':self.model=d
            elif k=='memory':self.memory_stats=d
            elif k=='snapshot':
                self.snapshot=d
                for task in d['overdue']:
                    if task['id'] not in self.notice_ids:
                        self.notice_ids.add(task['id'])
                        if not self.focus:self.feed.appendleft(('ЗАДАЧА','Срок: '+task['title']));self.root.bell()
            elif k=='tray_ready':self.root.withdraw()
            elif k=='show':self.root.deiconify();self.root.lift()
            elif k=='exit':self.j.close();return
            elif k=='remote':
                if d in ('guardian','gaming','night') and (not self.j.busy or self.j.listening) and messagebox.askyesno('MARK III','Выполнить запрос с телефона: '+d+'?',parent=self.root,default='no'):self.submit({'guardian':'протокол страж','gaming':'протокол гейминг','night':'протокол ночь'}[d])
        self.tick+=1;self.refresh_status()
        if self.page=='COMMAND CENTER' and self.shell.winfo_ismapped():self.animate_globe();self.draw_gauges();self.draw_memory()
        if self.shell.winfo_ismapped():self.draw_wave()
        self.root.after(200,self.update)
    def refresh_status(self):
        j=self.j;state=j.state_text.get();self.voice_state.configure(text=state);self.talk.configure(text='◈  TALK TO JARVIS  /  '+state[:65]);self.clock.configure(text=datetime.now().strftime('%d.%m.%Y   %H:%M:%S'))
        self.mic.configure(text=j.mic.cget('text'),state=j.mic.cget('state'))
        last=next((x[2] for x in reversed(self.history) if x[1]=='JARVIS'),'—');self.lastline.configure(text='JARVIS  /  '+last.replace('\n',' ')[:min(140,max(40,self.shell.winfo_width()//8))])
        self.system_label.configure(text='●  '+('ТЕМПЕРАТУРА!' if self.warned else 'SYSTEM ONLINE'),fg=RED if self.warned else GREEN)
        vals={'core':('Загрузка' if j.model_loading else 'Обработка' if j.busy and not j.listening else 'Готов'),'memory':str(self.memory_stats.get('facts','—'))+' фактов','voice':('Говорю' if j.speaking.is_set() else 'Слушаю' if j.listening else 'Пауза'),'agents':'6 модулей','llm':('Online' if self.ollama else 'Offline' if self.ollama is False else '—'),'system':('Нагрев' if self.warned else 'Мониторинг')}
        for k,v in vals.items():self.overview[k].configure(text=v)
        self.net.configure(text='LOCAL • '+('OLLAMA ONLINE' if self.ollama else 'OLLAMA OFFLINE' if self.ollama is False else 'ПРОВЕРКА'))
        cfg=self.cfg;provider={'ollama':str(len(self.models))+' моделей' if self.ollama else 'Не подключена','cloud':'Не подключены'}
        for k in ('fast','reason','code','vision'):provider[k]=cfg[k] if cfg[k] in self.models else ('Не установлена' if cfg[k] else 'Не выбрана')
        for k,v in provider.items():self.provider_labels[k].configure(text=v[:max(10,min(24,self.provider_labels[k].winfo_width()//7))],fg=GREEN if (k=='ollama' and self.ollama) or (k not in ('ollama','cloud') and cfg[k] in self.models) else MUTED)
        for i,l in enumerate(self.timeline):
            ts=self.snapshot.get('today',[]);t=ts[i] if i<len(ts) else None;l.configure(text=('✓ ' if t['done'] else '• ')+t['due'][11:]+'   '+t['title'][:45] if t else ('Нет задач на сегодня' if i==0 and not ts else ''))
        actual=[('OLLAMA', 'Модели: '+str(len(self.models)) if self.ollama else 'Сервис не подключён'),('TASKS',str(len(self.snapshot.get('overdue',[])))+' просрочено')]+list(self.feed)
        for i,l in enumerate(self.feed_labels):l.configure(text=('◆ '+actual[i][0]+'\n    '+actual[i][1][:95]) if i<len(actual) else '',fg=RED if i<len(actual) and actual[i][0]=='GUARDIAN' else WHITE,wraplength=max(120,l.winfo_width()-5))
        self.temps.configure(text='CPU '+(str(self.metrics['cpu_temp'])+' °C' if self.metrics.get('cpu_temp') is not None else '—')+'    GPU '+(str(self.metrics['gpu_temp'])+' °C' if self.metrics.get('gpu_temp') is not None else '—'))
        self.agent_labels['CODING'].configure(text='●  CODE активен' if self.model.startswith('CODE') and j.generating.is_set() else 'Режим CODE',fg=GREEN if self.model.startswith('CODE') and j.generating.is_set() else MUTED)
        self.agent_labels['RESEARCH'].configure(text='●  Обработка' if j.generating.is_set() and not self.model.startswith('CODE') else 'Вопрос нейросети',fg=GREEN if j.generating.is_set() and not self.model.startswith('CODE') else MUTED)
        self.agent_labels['TASK'].configure(text=str(sum(not t['done'] for t in self.snapshot.get('tasks',[])))+' открытых задач')
        self.agent_labels['MEMORY'].configure(text=str(self.memory_stats.get('facts','—'))+' сохранённых фактов')
        self.agent_labels['SYSTEM'].configure(text='●  Мониторинг' if self.metrics else 'Ожидание данных',fg=GREEN if self.metrics else MUTED)
        self.memtext.configure(text=f"Факты {self.memory_stats.get('facts','—')}  •  Диалоги {self.memory_stats.get('conversation','—')}  •  Сессия {self.session_commands}")
    def animate_globe(self):
        c=self.canvas;w,h=c.winfo_width(),c.winfo_height();c.delete('all')
        if w<30 or h<30:return
        x,y=w/2,h*.46;r=min(w*.30,h*.40);angle=self.tick*.045;col=GREEN if self.j.listening else PURPLE if self.j.generating.is_set() else CYAN
        for ix in range(12,int(w),22):
            for iy in range(12,int(h),22):c.create_oval(ix,iy,ix+1,iy+1,fill='#14364a',outline='')
        for rad in (r+7,r+13,r+20):c.create_oval(x-rad,y-rad,x+rad,y+rad,outline='#10354a')
        # Project a rotating latitude/longitude mesh with depth-aware brightness.
        def project(phi,theta):
            xx=math.cos(phi)*math.cos(theta+angle);zz=math.cos(phi)*math.sin(theta+angle);yy=math.sin(phi);tilt=.28
            return x+r*xx,y-r*(yy*math.cos(tilt)-zz*math.sin(tilt)),yy*math.sin(tilt)+zz*math.cos(tilt)
        for lat in range(-75,76,15):
            points=[project(math.radians(lat),i*math.pi/24) for i in range(49)]
            for a,b in zip(points,points[1:]):c.create_line(a[:2],b[:2],fill='#266685' if (a[2]+b[2])>0 else '#12374d')
        for lng in range(0,360,20):
            pts=[project(math.radians(i),math.radians(lng)) for i in range(-90,91,10)]
            for a,b in zip(pts,pts[1:]):c.create_line(a[:2],b[:2],fill='#266685' if (a[2]+b[2])>0 else '#12374d')
        c.create_oval(x-r-3,y-r-3,x+r+3,y+r+3,outline='#174a60',width=3);c.create_oval(x-r,y-r,x+r,y+r,outline='#39b9dc',width=2)
        for i in range(16):
            px,py,depth=project(math.radians(-60+(i*37)%120),i*2.399);sz=2.1 if depth>0 else 1.2;c.create_oval(px-sz,py-sz,px+sz,py+sz,fill=col if depth>0 else '#246480',outline='')
        for k in range(3):
            a=(k*.8-.8);pts=[]
            for i in range(97):
                t=i*math.pi/48;u=r*1.65*math.cos(t);v=r*.32*math.sin(t);pts.extend((x+u*math.cos(a)-v*math.sin(a),y+u*math.sin(a)+v*math.cos(a)))
            c.create_line(*pts,fill='#1c5d78',width=1);t=angle*(1+k*.35)+k*2;u=r*1.65*math.cos(t);v=r*.32*math.sin(t);px=x+u*math.cos(a)-v*math.sin(a);py=y+u*math.sin(a)+v*math.cos(a);c.create_oval(px-4,py-4,px+4,py+4,fill=col,outline='')
        c.create_rectangle(x-r*.92,y-24,x+r*.92,y+30,fill='#081b2b',outline='#10354a');c.create_text(x,y-8,text='J A R V I S',font=(FONT,max(12,min(27,int(r*.23))),'bold'),fill=col);c.create_text(x,y+17,text='AI CORE  /  MK III',font=(FONT,max(7,min(10,int(r*.13))),'bold'),fill=MUTED)
        for i in range(3):c.create_oval(x-r*(1.15+i*.13),h*.87-5-i*2,x+r*(1.15+i*.13),h*.87+5+i*2,outline='#1d607a')
        c.create_text(w/2,h-8,text=self.model[:58],font=(FONT,8),fill=MUTED,anchor='s')
    def draw_wave(self):
        c=self.wave;w,h=c.winfo_width(),c.winfo_height();c.delete('all');active=self.j.speaking.is_set() or self.j.listening or self.j.generating.is_set()
        for i in range(35):
            x=(i+.5)*w/35;v=(3+13*math.sin(i*1.2+self.tick*.7)**2)*(.3+.7*math.sin(i*math.pi/35)) if active else 2;c.create_line(x,h/2-v,x,h/2+v,fill=CYAN if active else EDGE,width=2)
    def draw_gauges(self):
        c=self.gauges;w,h=c.winfo_width(),c.winfo_height();c.delete('all');r=min(w/9,h*.31,36);y=max(r+5,h*.40)
        for i,k in enumerate(('cpu','ram','disk','gpu')):
            x=w*(i+.5)/4;v=self.metrics.get(k);c.create_oval(x-r,y-r,x+r,y+r,outline='#1b3d50',width=5)
            if v is not None:c.create_arc(x-r,y-r,x+r,y+r,start=90,extent=-min(100,max(0,v))*3.6,style='arc',outline=PURPLE if k=='gpu' else CYAN,width=5)
            c.create_text(x,y-7,text=k.upper(),font=(FONT,8),fill=MUTED);c.create_text(x,y+9,text='—' if v is None else str(v)+'%',font=(FONT,10,'bold'),fill=WHITE)
        vals=list(self.cpu_history);y0=max(y+r+5,h*.78)
        if len(vals)>1 and h-y0>5:
            pts=[(5+i*(w-10)/(len(vals)-1),h-3-v*(h-y0-3)/100) for i,v in enumerate(vals)];c.create_line(*[v for p in pts for v in p],fill=CYAN,width=2)
    def draw_memory(self):
        c=self.memcanvas;w,h=c.winfo_width(),c.winfo_height();c.delete('all')
        # Real counts, not a purported graph of semantic relationships.
        keys=('facts','conversation','shortcuts');values=[self.memory_stats.get(k,0) for k in keys];mx=max(1,*values)
        for i,(k,v) in enumerate(zip(('Факты','Диалоги','Навыки'),values)):
            y=(i+.5)*h/3;c.create_text(3,y,text=k,fill=MUTED,font=(FONT,8),anchor='w');x=min(72,w*.35);c.create_rectangle(x,y-4,w-26,y+4,fill='#17384b',outline='');c.create_rectangle(x,y-4,max(x,x+(w-26-x)*v/mx),y+4,fill=CYAN,outline='');c.create_text(w-4,y,text=str(v) if self.memory_stats else '—',fill=WHITE,font=(FONT,8),anchor='e')
    def navigate(self,page):
        self.page=page
        for k,b in self.nav.items():b.configure(bg='#15465e' if k==page else CARD,fg=CYAN if k==page else WHITE)
        if page=='COMMAND CENTER':self.detail.grid_remove();self.home.grid();return
        self.home.grid_remove();self.detail.grid(row=0,column=0,sticky='nsew')
        for w in self.detail.winfo_children():w.destroy()
        head=tk.Frame(self.detail,bg='#102b40');head.pack(fill='x');self.label(page,17,CYAN,True,head).pack(side='left',padx=15,pady=10);self.button(head,'← Центр',lambda:self.navigate('COMMAND CENTER')).pack(side='right',padx=10)
        p=tk.Frame(self.detail,bg=PANEL);p.pack(fill='both',expand=True,padx=15,pady=12)
        if page=='AI CORE':self.core_page(p)
        elif page=='AGENTS':
            self.label('Шесть инструментальных модулей. Используют общий движок JARVIS, а не независимые фоновые ИИ.',10,MUTED,False,p,wraplength=690,justify='left').pack(anchor='w',pady=8);g=tk.Frame(p,bg=PANEL);g.pack(fill='x');self.agent_grid(g,False)
        elif page in ('TASKS','CALENDAR'):self.task_page(p,page=='CALENDAR')
        elif page=='MEMORY':self.memory_page(p)
        elif page=='CONVERSATIONS':self.chat_page(p)
        elif page=='KNOWLEDGE':self.notes_page(p)
        elif page=='TOOLS':self.tools_page(p)
        elif page=='WORKFLOWS':self.workflow_page(p)
    def core_page(self,p):
        self.label('Маршрутизация локальных моделей Ollama',14,WHITE,True,p).pack(anchor='w',pady=(0,8))
        self.label('Активная модель: '+self.model,11,CYAN,False,p).pack(anchor='w',pady=5)
        self.label('Модели: '+(', '.join(self.models) or 'не получены'),10,MUTED,False,p,wraplength=700,justify='left').pack(anchor='w',pady=6)
        for text,fn in [('Модели, ARCHITECT и Telegram',self.settings),('Микрофон, системный голос, Qwen',self.j.show_settings),('Диагностика PHOENIX',lambda:self.submit('протокол феникс')),('Обновить список моделей',lambda:self.navigate('AI CORE')),('Классический вид (F10)',self.legacy_view)]:self.button(p,text,fn).pack(anchor='w',fill='x',pady=4)
        self.label('Облачные провайдеры не настроены этим обновлением. FAST / REASON / CODE / VISION работают через установленные модели Ollama.',10,MUTED,False,p,wraplength=700,justify='left').pack(anchor='w',pady=10)
    def tools_page(self,p):
        self.label('Оригинальные протоколы MARK II',14,WHITE,True,p).pack(anchor='w',pady=8)
        for text,cmd in [('GAMING — игровой режим','протокол гейминг'),('GUARDIAN — состояние компьютера','протокол страж'),('GENIUS — режим рассуждений','протокол гений'),('PHOENIX — диагностика','протокол феникс'),('ARCHITECT — предварительный DXF','протокол архитектор'),('NIGHT — резервная копия','протокол ночь'),('Автоматический выбор модели','автоматический выбор модели'),('Вкусняшки — исходный протокол','протокол вкусняшки')]:self.button(p,text,lambda c=cmd:self.submit(c)).pack(fill='x',pady=3)
        self.button(p,'VISION — анализ экрана',self.vision).pack(fill='x',pady=3);self.button(p,'Приложения и сайты / Opera GX',self.j.show_catalog).pack(fill='x',pady=3)
    def tree(self,p,cols,widths):
        wrap=tk.Frame(p,bg=PANEL);wrap.pack(fill='both',expand=True,pady=8)
        tree=ttk.Treeview(wrap,columns=cols,show='headings',selectmode='browse',height=10)
        for col,w in zip(cols,widths):tree.heading(col,text=col);tree.column(col,width=w,minwidth=60,stretch=True)
        scroll=ttk.Scrollbar(wrap,orient='vertical',command=tree.yview);tree.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');tree.pack(side='left',fill='both',expand=True);return tree
    def new_task(self):
        w=tk.Toplevel(self.root);w.title('Новая задача');w.geometry('440x250');w.transient(self.root);w.configure(bg=PANEL)
        f=tk.Frame(w,bg=PANEL);f.pack(fill='both',expand=True,padx=15,pady=12);fields={}
        for key,title,val in [('title','Название',''),('day','Дата (ГГГГ-ММ-ДД)',(datetime.now()+timedelta(hours=1)).date().isoformat()),('time','Время (ЧЧ:ММ)',(datetime.now()+timedelta(hours=1)).strftime('%H:%M'))]:
            self.label(title,10,WHITE,False,f).pack(anchor='w');v=tk.StringVar(value=val);fields[key]=v;ttk.Entry(f,textvariable=v).pack(fill='x',pady=(0,7))
        def save():
            try:data.add_task(fields['title'].get(),fields['day'].get()+'T'+fields['time'].get())
            except (ValueError,OSError) as e:messagebox.showerror('Задача',str(e),parent=w);return
            self.feed.appendleft(('TASKS','Добавлена задача: '+fields['title'].get()));w.destroy()
            if self.page in ('TASKS','CALENDAR'):self.navigate(self.page)
        self.button(f,'Сохранить',save).pack(fill='x')
    def task_page(self,p,calendar=False):
        row=tk.Frame(p,bg=PANEL);row.pack(fill='x');self.button(row,'+ Новая задача',self.new_task).pack(side='left',padx=3)
        day=tk.StringVar(value=date.today().isoformat())
        if calendar:
            self.label('Дата:',10,MUTED,False,row).pack(side='left',padx=5);ttk.Entry(row,textvariable=day,width=12).pack(side='left')
        tree=self.tree(p,('Срок','Задача','Статус'),(150,360,100))
        def refresh():
            try:
                d=date.fromisoformat(day.get()).isoformat() if calendar else None;rows=data.tasks(d)
            except ValueError:messagebox.showerror('Календарь','Используй ГГГГ-ММ-ДД.',parent=self.root);return
            tree.delete(*tree.get_children())
            for t in rows:tree.insert('','end',iid=str(t['id']),values=(t['due'].replace('T',' '),t['title'],'Готово' if t['done'] else 'Открыта'))
        def shift(n):
            try:day.set((date.fromisoformat(day.get())+timedelta(days=n)).isoformat());refresh()
            except ValueError:messagebox.showerror('Календарь','Неверная дата',parent=self.root)
        if calendar:
            self.button(row,'←',lambda:shift(-1)).pack(side='left',padx=3);self.button(row,'→',lambda:shift(1)).pack(side='left');self.button(row,'Показать',refresh).pack(side='left',padx=4)
        def action(op):
            if not tree.selection():return
            i=int(tree.selection()[0])
            if op=='delete':
                if not messagebox.askyesno('Удалить','Удалить выбранную задачу?',parent=self.root,default='no'):return
                data.delete_task(i)
            else:data.task_done(i,op=='done')
            refresh()
        bottom=tk.Frame(p,bg=PANEL);bottom.pack(fill='x')
        for t,op in [('Готово','done'),('Вернуть','open'),('Удалить','delete')]:self.button(bottom,t,lambda x=op:action(x)).pack(side='left',padx=3)
        self.button(bottom,'Обновить',refresh).pack(side='right');refresh()
        self.label('Напоминания попадают в Live Feed, пока JARVIS запущен. Часовой пояс — локальное время Windows.',9,MUTED,False,p,wraplength=700).pack(anchor='w',pady=6)
    def text_area(self,p):
        wrap=tk.Frame(p,bg=PANEL);wrap.pack(fill='both',expand=True,pady=5);s=ttk.Scrollbar(wrap);s.pack(side='right',fill='y');t=tk.Text(wrap,wrap='word',bg='#071725',fg=WHITE,insertbackground=CYAN,font=(FONT,11),relief='flat',padx=10,pady=9,yscrollcommand=s.set);t.pack(side='left',fill='both',expand=True);s.configure(command=t.yview);return t
    def put_text(self,widget,value):
        widget.configure(state='normal');widget.delete('1.0','end');widget.insert('end',value);widget.configure(state='disabled')
    def memory_page(self,p):
        from jarvis_ai import SECRET
        search=tk.StringVar();row=tk.Frame(p,bg=PANEL);row.pack(fill='x');ttk.Entry(row,textvariable=search).pack(side='left',fill='x',expand=True,padx=(0,5));area=self.text_area(p)
        def refresh():
            try:
                with self.j.dialogue.memory.connect() as c:
                    facts=[r[0] for r in c.execute('SELECT text FROM facts ORDER BY id DESC')];turns=c.execute('SELECT question,answer,created FROM conversation ORDER BY id DESC LIMIT 200').fetchall();skills=[r[0] for r in c.execute('SELECT name FROM shortcuts ORDER BY name')]
                s=search.get().casefold();items=['ФАКТЫ']+[v for v in facts if s in v.casefold() and not SECRET.search(v)]+['','НАВЫКИ']+[v for v in skills if s in v.casefold() and not SECRET.search(v)]+['','СОХРАНЁННЫЕ ДИАЛОГИ']+[f'{d}\nТы: {q}\nJARVIS: {a}\n' for q,a,d in turns if s in (q+' '+a).casefold() and not SECRET.search(q+' '+a)]
                self.put_text(area,'\n'.join(items))
            except Exception:self.put_text(area,'Память недоступна. Проверь исходный JARVIS.')
        self.button(row,'Поиск / обновить',refresh).pack(side='right');refresh()
    def chat_page(self,p):
        self.chatbox=self.text_area(p);self.refresh_chat();self.button(p,'Полный последний ответ',lambda:messagebox.showinfo('JARVIS',self.j.last_reply or 'Нет ответа',parent=self.root)).pack(anchor='e')
    def refresh_chat(self):
        self.put_text(self.chatbox,'\n\n'.join(f'{t}   {n}\n{s}' for t,n,s in self.history) or 'Диалог пока пуст.');self.chatbox.see('end')
    def notes_page(self,p):
        row=tk.Frame(p,bg=PANEL);row.pack(fill='x');q=tk.StringVar();ttk.Entry(row,textvariable=q).pack(side='left',fill='x',expand=True);self.label('Поиск заметок',9,MUTED,False,row).pack(side='left',padx=6)
        tree=self.tree(p,('Название','Создано'),(370,140));body=self.text_area(p);body.configure(height=5)
        def refresh():
            tree.delete(*tree.get_children());self.note_rows={str(n['id']):n for n in data.notes() if q.get().casefold() in (n['title']+' '+n['body']).casefold()}
            for i,n in self.note_rows.items():tree.insert('','end',iid=i,values=(n['title'],n['created'].replace('T',' ')))
            self.put_text(body,'Выбери заметку.')
        def selected(e=None):
            if tree.selection():self.put_text(body,self.note_rows[tree.selection()[0]]['body'])
        tree.bind('<<TreeviewSelect>>',selected)
        def create():
            w=tk.Toplevel(self.root);w.title('Новая заметка');w.geometry('520x380');w.configure(bg=PANEL);w.transient(self.root);f=tk.Frame(w,bg=PANEL);f.pack(fill='both',expand=True,padx=10,pady=10);title=ttk.Entry(f);title.pack(fill='x');text=self.text_area(f)
            def save():
                try:data.add_note(title.get(),text.get('1.0','end'))
                except ValueError as e:messagebox.showerror('Заметка',str(e),parent=w);return
                w.destroy();refresh()
            self.button(f,'Сохранить',save).pack(fill='x')
        def delete():
            if tree.selection() and messagebox.askyesno('Заметка','Удалить заметку?',parent=self.root,default='no'):data.delete_note(int(tree.selection()[0]));refresh()
        self.button(row,'Найти',refresh).pack(side='right');self.button(p,'+ Новая заметка',create).pack(side='left',padx=3);self.button(p,'Удалить',delete).pack(side='left');refresh()
    def workflow_page(self,p):
        self.label('Сохранённые навыки оригинального JARVIS',14,WHITE,True,p).pack(anchor='w',pady=8)
        try:names=self.j.dialogue.memory.shortcut_names()
        except Exception:names=[]
        for n in names:self.button(p,n,lambda name=n:self.submit('навык '+name)).pack(fill='x',pady=3)
        if not names:self.label('Пока нет сохранённых навыков.',11,MUTED,False,p).pack(anchor='w',pady=8)
        self.button(p,'+ Создать workflow вручную',self.create_workflow).pack(fill='x',pady=6);self.button(p,'Создать навык через ИИ',lambda:(self.entry.delete(0,'end'),self.entry.insert(0,'создай навык '),self.entry.focus_set())).pack(fill='x',pady=3);self.button(p,'Протоколы',lambda:self.navigate('TOOLS')).pack(fill='x')
        self.label('Выполнение навыков остаётся под контролем исходного маршрутизатора и подтверждений. Новый экран не запускает команды автоматически.',10,MUTED,False,p,wraplength=690,justify='left').pack(anchor='w',pady=8)

    def create_workflow(self):
        w=tk.Toplevel(self.root);w.title('Новый workflow');w.geometry('510x365');w.configure(bg=PANEL);w.transient(self.root);f=tk.Frame(w,bg=PANEL);f.pack(fill='both',expand=True,padx=12,pady=12)
        self.label('Название навыка',11,WHITE,True,f).pack(anchor='w');name=ttk.Entry(f);name.pack(fill='x',pady=5);fields=[]
        self.label('До трёх действий. Пустые строки пропускаются.',9,MUTED,False,f).pack(anchor='w',pady=4)
        for i in range(3):
            row=tk.Frame(f,bg=PANEL);row.pack(fill='x',pady=5);kind=ttk.Combobox(row,values=['Приложение','Поиск'],state='readonly',width=15);kind.set('Приложение');kind.pack(side='left',padx=(0,5));entry=ttk.Entry(row);entry.pack(side='left',fill='x',expand=True);fields.append((kind,entry))
        self.label('Например: Калькулятор, Блокнот. Для поиска укажи запрос, а не адрес файла.',9,MUTED,False,f,wraplength=460,justify='left').pack(anchor='w',pady=7)
        def save():
            from jarvis_ai import validate_actions,label,normalize,AIError
            try:
                actions=validate_actions([{'kind':'open_app','name':e.get()} if k.get()=='Приложение' else {'kind':'search_web','query':e.get()} for k,e in fields if e.get().strip()])
                n=normalize(name.get());old=self.j.dialogue.memory.shortcut_names()
                if not messagebox.askyesno('Сохранить workflow',('Заменить существующий навык?\n' if n in old else 'Сохранить новый навык?\n')+'\n'.join(label(a) for a in actions)+'\nСейчас действия не выполняются.',parent=w,default='no'):return
                self.j.dialogue.memory.save_shortcut(name.get(),actions)
            except (AIError,ValueError,OSError) as exc:messagebox.showerror('Workflow',str(exc),parent=w);return
            w.destroy();self.navigate('WORKFLOWS')
        self.button(f,'Сохранить workflow',save).pack(fill='x',pady=5)
