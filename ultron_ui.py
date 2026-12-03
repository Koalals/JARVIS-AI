"""ULTRON: a new workspace shell above the existing MARK V engine."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from pathlib import Path
import time, math, os, sys, json, subprocess, threading, queue, re
from datetime import datetime
import mark3_ui as old
import mark5_ui as base
import mark3_data as data
import mark4_services as m
import mark5_services as s
import mark5_neural as neural
import music_unified as music
import ace_only
import ultron_hub as hub

BG='#0b0d12'; PANEL='#12161f'; CARD='#1b202c'; EDGE='#30394a'; TEXT='#edf0f7'; DIM='#99a4b7'; RED='#ff655e'; AMBER='#ffb55f'; MINT='#68e1b5'; ACCENT='#ff7e70'; PURPLE='#b9a3ff'; FONT='Segoe UI'
COLORS={'#050e1b':BG,'#0a1a2b':PANEL,'#0c2437':CARD,'#16455d':EDGE,'#43d8f6':ACCENT,'#def5ff':TEXT,'#83a8bd':DIM,'#4ee5bb':MINT,'#f4c778':AMBER,'#a8a2ff':PURPLE,'#ff8b92':RED,'#102b40':CARD,'#071726':'#0d1017','#071826':'#0d1017','#15465e':'#402729','#16465d':'#402729','#0d2537':'#1c2432','#12627b':'#a6423e','#13374c':'#35252a','#a5e8fb':TEXT}
for key,value in dict(BG=BG,PANEL=PANEL,CARD=CARD,EDGE=EDGE,CYAN=ACCENT,WHITE=TEXT,MUTED=DIM,GREEN=MINT,GOLD=AMBER,PURPLE=PURPLE,RED=RED).items():setattr(old,key,value)
PAGES=[('COMMAND CENTER','Обзор'),('CONVERSATIONS','Диалог'),('BEAT STUDIO','Музыка / FL Studio'),('U_PROJECTS','Проекты'),('TASKS','Задачи'),('U_TIME','Время и привычки'),('U_VAULT','Документы'),('MEMORY','Память'),('U_MISSIONS','Автоматизация'),('TOOLS','Протоколы'),('NEXUS','Инструменты'),('U_VOICE','Голос и модели'),('U_HEALTH','Система и обслуживание')]
TITLES=dict(PAGES)

def fmt(seconds):
    n=int(seconds);return f'{n//3600:02}:{n//60%60:02}:{n%60:02}'

class Dashboard(base.Dashboard):
    def __init__(self,j):
        self.hub_panel=None;self.hub_queue=queue.Queue();self.hub_cancel=threading.Event();self.hub_busy=False;self.hub_data={};self.hub_updated=0;self.ultron_last='';self.beat_search=None;self.hub_polling=False;self.hub_visible_refresh=None;self.beat_started=None
        self._beat_search_task=None
        super().__init__(j)
        self.root.bind('<F4>',lambda event:self.workshop());self.root.title('Джарвис  /  Альтрон 2.0');self.root.minsize(1000,690)
        self.apply_theme();self.root.bind('<Control-p>',lambda e:self.palette());self.root.bind('<F6>',lambda e:self.navigate('U_VOICE'));self.root.bind('<F8>',lambda e:self.open_nexus('Beat Studio'));self.root.bind('<F7>',lambda e:self.open_nexus('Beat Studio'))
        self.root.after(350,self.hub_tick)
        self.feed.appendleft(('ULTRON','Локальная рабочая среда • Ctrl+P — поиск действий'))
        # Do not replace old tools; open a new shell around them.
    def label(self,text,size=10,color=TEXT,bold=False,parent=None,**kw):
        p=parent if parent is not None else self.panel
        return tk.Label(p,text=text,bg=p.cget('bg'),fg=COLORS.get(color,color),font=(FONT,size,'bold' if bold else 'normal'),bd=0,**kw)
    def button(self,parent,text,command,**kw):
        return tk.Button(parent,text=text,command=command,bg=CARD,fg=TEXT,activebackground='#402729',activeforeground=ACCENT,relief='flat',bd=0,highlightthickness=0,pady=5,font=(FONT,10,'bold'),cursor='hand2',**kw)
    def apply_theme(self):
        style=ttk.Style(self.root)
        try:style.theme_use('clam')
        except tk.TclError:pass
        style.configure('.',background=PANEL,foreground=TEXT,font=(FONT,10),bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,fieldbackground=CARD)
        for name in ('TEntry','TCombobox','Music.TCombobox'):
            style.configure(name,fieldbackground=CARD,background=CARD,foreground=TEXT,insertcolor=ACCENT,arrowcolor=ACCENT,padding=5)
            style.map(name,fieldbackground=[('readonly',CARD),('!disabled',CARD)],foreground=[('readonly',TEXT),('!disabled',TEXT)],selectbackground=[('readonly',CARD)],selectforeground=[('readonly',TEXT)])
        for name in ('Treeview','Nexus.Treeview'):
            style.configure(name,background='#0d1017',fieldbackground='#0d1017',foreground=TEXT,rowheight=29,borderwidth=0)
            style.configure(name+'.Heading',background=CARD,foreground=DIM,font=(FONT,9,'bold'),padding=6)
            style.map(name,background=[('selected','#402729')],foreground=[('selected',TEXT)])
        style.configure('TNotebook',background=BG,borderwidth=0);style.configure('Nexus.TNotebook',background=BG,borderwidth=0)
        for name in ('TNotebook.Tab','Nexus.TNotebook.Tab'):
            style.configure(name,background=CARD,foreground=DIM,padding=(10,8));style.map(name,background=[('selected','#402729')],foreground=[('selected',ACCENT)])
        self.recolor(self.shell)
    def recolor(self,w):
        if isinstance(w,(tk.Frame,tk.Label,tk.Button,tk.Text,tk.Canvas,tk.Entry)):
            for k in ('bg','fg','highlightbackground','activebackground','activeforeground','insertbackground'):
                try:
                    v=w.cget(k);new=COLORS.get(v)
                    if new:w.configure(**{k:new})
                except tk.TclError:pass
        for x in w.winfo_children():self.recolor(x)
    def primary(self,p,text,fn):
        b=self.button(p,text,fn);b.configure(bg='#9f3c3a',fg='#ffffff',activebackground='#b94f4a');return b
    def sidebar_ui(self):
        p=self.sidebar;p.configure(width=214,bg=PANEL,highlightthickness=0)
        logo=tk.Frame(p,bg=PANEL);logo.pack(fill='x',padx=14,pady=(15,10));self.label('◈  ULTRON',22,ACCENT,True,logo).pack(anchor='w');self.label('PERSONAL AI  /  LOCAL',8,DIM,True,logo).pack(anchor='w',pady=(3,0))
        groups=[('ОСНОВНОЕ',PAGES[:3]),('РАБОЧАЯ СРЕДА',PAGES[3:8]),('УПРАВЛЕНИЕ',PAGES[8:])]
        for title,items in groups:
            self.label(title,8,DIM,True,p).pack(anchor='w',padx=15,pady=(7,2))
            for key,caption in items:
                b=self.button(p,caption,lambda k=key:self.navigate(k),anchor='w',padx=10);b.configure(pady=3,font=(FONT,9,'bold'));b.pack(fill='x',padx=9,pady=1);self.nav[key]=b
        v=tk.Frame(p,bg=CARD);v.pack(side='bottom',fill='x',padx=9,pady=9)
        self.voice_state=self.label('Ожидание',9,DIM,False,v,wraplength=180);self.voice_state.pack(fill='x',pady=(5,0))
        self.wave=tk.Canvas(v,bg=CARD,height=25,width=1,highlightthickness=0);self.wave.pack(fill='x')
        self.mic=self.button(v,'Слушать',self.j.listen);self.mic.pack(fill='x',padx=5);self.focus_btn=self.button(v,'Тихий режим',self.toggle_focus);self.focus_btn.pack(fill='x',padx=5,pady=(0,5))
        self.highlight('COMMAND CENTER')
    def highlight(self,page):
        for k,b in self.nav.items():b.configure(bg='#402729' if k==page else PANEL,fg=ACCENT if k==page else TEXT)
    def footer_ui(self):
        f=tk.Frame(self.shell,bg=PANEL);f.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(8,0));f.columnconfigure(1,weight=1)
        self.net=self.label('LOCAL • —',9,DIM,True,f);self.net.grid(row=0,column=0,padx=12,pady=4)
        self.talk=self.label('ULTRON / Готов',10,ACCENT,True,f);self.talk.grid(row=0,column=1)
        self.button(f,'ОСТАНОВИТЬ',self.stop_all).grid(row=0,column=2,padx=6)
        self.lastline=self.label('—',9,DIM,False,f,anchor='w');self.lastline.grid(row=1,column=0,columnspan=3,sticky='ew',padx=12)
        line=tk.Frame(f,bg=PANEL);line.grid(row=2,column=0,columnspan=3,sticky='ew',padx=10,pady=7)
        self.entry=tk.Entry(line,bg='#0d1017',fg=TEXT,insertbackground=ACCENT,relief='flat',highlightbackground=EDGE,highlightthickness=1,font=(FONT,12));self.entry.pack(side='left',fill='x',expand=True,ipady=7);self.entry.bind('<Return>',self.send_entry)
        self.primary(line,'Выполнить  ↵',self.send_entry).pack(side='left',padx=7);self.button(line,'Мастерская · F4',self.workshop).pack(side='left',padx=3);self.button(line,'Ctrl+P',self.palette).pack(side='left')
    def home_ui(self):
        h=self.home;h.columnconfigure(0,weight=3);h.columnconfigure(1,weight=2);h.rowconfigure(1,weight=3);h.rowconfigure(2,weight=2)
        intro=tk.Frame(h,bg=BG);intro.grid(row=0,column=0,columnspan=2,sticky='ew',padx=10,pady=(6,10));self.label('Командный центр',24,TEXT,True,intro).pack(anchor='w');self.label('Твои проекты, музыка и локальный ИИ — в одной рабочей среде.',10,DIM,False,intro).pack(anchor='w')
        core=self.panel_card(h,'ULTRON  /  NEURAL CORE',1,0);self.canvas=tk.Canvas(core,bg='#0d1017',width=1,height=1,highlightthickness=0);self.canvas.pack(fill='both',expand=True)
        self.overview={};row=tk.Frame(core,bg=PANEL);row.pack(fill='x')
        for k,title in [('core','Ядро'),('voice','Речь'),('llm','Ollama')]:
            f=tk.Frame(row,bg=PANEL);f.pack(side='left',expand=True,fill='x');self.label(title,9,DIM,False,f).pack();self.overview[k]=self.label('—',10,MINT,True,f);self.overview[k].pack()
        hidden=tk.Frame(h,bg=PANEL)
        for k in ('memory','agents','system'):self.overview[k]=self.label('—',9,DIM,False,hidden)
        self.provider_labels={k:self.label('—',9,DIM,False,hidden) for k in ('ollama','fast','reason','code','vision','cloud')}
        self.agent_labels={k:self.label('—',9,DIM,False,hidden) for k in ('CODING','RESEARCH','TASK','MEMORY','SYSTEM')}
        self.memcanvas=tk.Canvas(hidden);self.memtext=self.label('—',9,DIM,False,hidden);self.feed_labels=[self.label('—',9,DIM,False,hidden) for _ in range(5)]
        quick=self.panel_card(h,'РАБОЧИЕ ПРОСТРАНСТВА',1,1)
        for text,desc,key in [('Музыка','ACE-Step • WAV / FLP','BEAT STUDIO'),('Проекты','Чек-листы, ресурсы и прогресс','U_PROJECTS'),('Диалог','Голос и локальная нейросеть','CONVERSATIONS'),('Автоматизация','Сценарии с предпросмотром','U_MISSIONS')]:
            box=tk.Frame(quick,bg=CARD);box.pack(fill='both',expand=True,pady=3);self.button(box,text+'   →',lambda k=key:self.navigate(k),anchor='w',padx=10).pack(fill='x');self.label(desc,9,DIM,False,box).pack(anchor='w',padx=10,pady=(0,4))
        work=self.panel_card(h,'СЕГОДНЯ  /  ПРОДУКТИВНОСТЬ',2,0);self.hub_tiles={};tiles=tk.Frame(work,bg=PANEL);tiles.pack(fill='x')
        for k,title in [('projects','Проекты'),('completed','Шаги готовы'),('habits','Привычки'),('minutes','Минуты')]:
            f=tk.Frame(tiles,bg=CARD);f.pack(side='left',expand=True,fill='x',padx=3,pady=3);self.label(title,8,DIM,True,f).pack(pady=(5,0));self.hub_tiles[k]=self.label('—',20,ACCENT,True,f);self.hub_tiles[k].pack(pady=(0,4))
        self.timeline=[]
        for _ in range(2):
            l=self.label('—',9,TEXT,False,work,anchor='w',wraplength=400,justify='left');l.pack(fill='both',expand=True);self.timeline.append(l)
        self.button(work,'Открыть задачи  →',lambda:self.navigate('TASKS')).pack(fill='x')
        syscard=self.panel_card(h,'РЕСУРСЫ КОМПЬЮТЕРА',2,1);self.gauges=tk.Canvas(syscard,bg=PANEL,width=1,height=1,highlightthickness=0);self.gauges.pack(fill='both',expand=True);self.temps=self.label('CPU —  GPU —',9,DIM,False,syscard);self.temps.pack(fill='x')
    def animate_globe(self):
        try:
            c=self.canvas
            if self.page!='COMMAND CENTER' or not c.winfo_ismapped():return
            clock=time.monotonic()
            if clock-getattr(self,'_last_globe',0)<.12:return
            self._last_globe=clock
            w,h=c.winfo_width(),c.winfo_height();c.delete('all')
            if w<20 or h<20:return
            x,y=w/2,h/2;r=max(12,min(w*.27,h*.38));t=self.tick*.045
            for rr in (1.32,1.15,.88):c.create_oval(x-r*rr,y-r*rr,x+r*rr,y+r*rr,outline='#342e3c',width=1)
            for angle in range(0,360,12):
                a=math.radians(angle)+t*.1;z=r*1.23;c.create_line(x+math.cos(a)*z,y+math.sin(a)*z,x+math.cos(a)*(z+5),y+math.sin(a)*(z+5),fill='#74504f')
            for i in range(3):c.create_arc(x-r*(1.08+i*.08),y-r*(1.08+i*.08),x+r*(1.08+i*.08),y+r*(1.08+i*.08),start=(self.tick*(2+i)+i*95)%360,extent=76+i*12,style='arc',outline=ACCENT if i!=1 else AMBER,width=2)
            # Rotating wireframe polyhedral core, projected in 3D.
            points=[];edges=[]
            for lat in range(1,7):
                phi=math.pi*lat/7
                for lon in range(16):
                    th=2*math.pi*lon/16+t;px=math.sin(phi)*math.cos(th);py=math.cos(phi);pz=math.sin(phi)*math.sin(th);points.append((x+r*px,y+r*(py*.91+pz*.25),pz))
                    idx=(lat-1)*16+lon;edges.append((idx,(lat-1)*16+(lon+1)%16));
                    if lat<6:edges.append((idx,idx+16))
            for a,b in edges:
                p,q=points[a],points[b];c.create_line(p[0],p[1],q[0],q[1],fill='#6f4748' if p[2]+q[2]>0 else '#302a36')
            for px,py,pz in points:
                if pz>.55:c.create_oval(px-1.6,py-1.6,px+1.6,py+1.6,fill=AMBER,outline='')
            c.create_rectangle(x-r*.85,y-23,x+r*.85,y+24,fill='#0d1017',outline='');c.create_text(x,y-7,text='U L T R O N',fill=ACCENT,font=(FONT,max(12,min(23,int(r/5))), 'bold'));c.create_text(x,y+17,text='LOCAL INTELLIGENCE',fill=DIM,font=(FONT,8,'bold'))
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.animate_globe', _ul2_error)
            raise
    def navigate(self,page):
        try:
            if self.hub_panel is not None:self.hub_panel.grid_remove()
            self.hub_visible_refresh=None
            if page.startswith('U_'):
                if self.workspace is not None:self.workspace.grid_remove()
                if self.music_workspace is not None:self.music_workspace.grid_remove()
                self.home.grid_remove();self.detail.grid_remove();self.page=page
                if self.hub_panel is not None:self.hub_panel.destroy()
                self.hub_panel=tk.Frame(self.body,bg=PANEL);self.hub_panel.grid(row=0,column=0,sticky='nsew')
                head=tk.Frame(self.hub_panel,bg=PANEL);head.pack(fill='x',padx=16,pady=(13,5));self.label(TITLES.get(page,page),21,TEXT,True,head).pack(side='left');self.label('ULTRON / LOCAL',9,DIM,True,head).pack(side='right')
                body=tk.Frame(self.hub_panel,bg=PANEL);body.pack(fill='both',expand=True,padx=10,pady=(0,8))
                {'U_PROJECTS':self.projects_page,'U_TIME':self.time_page,'U_VAULT':self.vault_page,'U_MISSIONS':self.missions_page,'U_VOICE':self.voice_page,'U_HEALTH':self.health_page}[page](body)
            elif page=='BEAT STUDIO':self.open_nexus('Beat Studio');return
            elif page=='NEXUS':self.open_nexus();return
            else:super().navigate(page)
            self.highlight(page);self.recolor(self.body)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.navigate', _ul2_error)
            raise
    def open_nexus(self,tab=None):
        try:
            if self.hub_panel is not None:self.hub_panel.grid_remove()
            self.hub_visible_refresh=None
            super().open_nexus(tab);self.highlight(self.page);self.apply_theme()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.open_nexus', _ul2_error)
            raise
    def settings_menu(self):self.navigate('U_VOICE')
    def workshop(self):
        from ultron_tools.integration import open_panel
        return open_panel(self)

    def palette(self):
        try:
            from ultron_tools.integration import visible_actions
            active = visible_actions(self.root)
            w=tk.Toplevel(self.root);w.title('ULTRON / Поиск действий');w.geometry('510x450');w.configure(bg=PANEL);w.transient(self.root)
            q=tk.StringVar();e=ttk.Entry(w,textvariable=q);e.pack(fill='x',padx=12,pady=12);box=tk.Listbox(w,bg='#0d1017',fg=TEXT,selectbackground='#402729',relief='flat',font=(FONT,11));box.pack(fill='both',expand=True,padx=12,pady=(0,10));entries=[]
            all_items=[(label,lambda k=k:self.navigate(k)) for k,label in PAGES]+[('Календарь',lambda:self.navigate('CALENDAR')),('База знаний',lambda:self.navigate('KNOWLEDGE')),('Старые сценарии',lambda:self.navigate('WORKFLOWS')),('AI Lab',lambda:self.open_nexus('AI Lab')),('Файловый поиск',lambda:self.open_nexus('Файлы')),('Таймеры',lambda:self.open_nexus('Планировщик')),('Избранные команды',lambda:self.open_nexus('Команды')),('Системные протоколы',lambda:self.navigate('TOOLS'))]
            all_items.insert(0,('Мастерская — каталог инструментов',self.workshop))
            all_items.extend(('На экране · '+label, widget.invoke) for label,widget in active if label!='Ctrl+P')
            def refresh(*a):
                entries[:]=[(n,f) for n,f in all_items if q.get().casefold() in n.casefold()];box.delete(0,'end')
                for n,f in entries:box.insert('end',n)
                if entries:box.selection_set(0)
            def open_it(event=None):
                if box.curselection():fn=entries[box.curselection()[0]][1];w.destroy();fn()
            q.trace_add('write',refresh);e.bind('<Return>',open_it);box.bind('<Double-1>',open_it);box.bind('<Return>',open_it);w.bind('<Escape>',lambda e:w.destroy());self.primary(w,'Открыть',open_it).pack(fill='x',padx=12,pady=(0,12));refresh();e.focus_set()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.palette', _ul2_error)
            raise
    def ui_action(self,fn,refresh=None):
        try:r=fn();refresh() if refresh else None;return r
        except Exception as e:messagebox.showerror('ULTRON',str(e),parent=self.root)
    def select_id(self,tree):
        return int(tree.selection()[0]) if tree.selection() else None
    def gridtree(self,p,cols,widths,height=7):
        wrap=tk.Frame(p,bg=PANEL);wrap.pack(fill='both',expand=True,padx=5,pady=4)
        t=ttk.Treeview(wrap,columns=tuple(str(i) for i in range(len(cols))),show='headings',height=height,selectmode='browse')
        for i,(label,width) in enumerate(zip(cols,widths)):t.heading(str(i),text=label);t.column(str(i),width=width,minwidth=60,stretch=True)
        sc=ttk.Scrollbar(wrap,orient='vertical',command=t.yview);sc.pack(side='right',fill='y');t.configure(yscrollcommand=sc.set);t.pack(side='left',fill='both',expand=True);return t
    def table_rows(self,t,rows):
        try:
            selected=t.selection();t.delete(*t.get_children())
            for i,vals in rows:t.insert('','end',iid=str(i),values=vals)
            if selected and t.exists(selected[0]):t.selection_set(selected[0])
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.table_rows', _ul2_error)
            raise
    def actions(self,p,specs):
        f=tk.Frame(p,bg=PANEL);f.pack(fill='x',padx=5,pady=3)
        for title,fn in specs:self.button(f,title,fn).pack(side='left',padx=3)
        return f
    def edit_dialog(self,title,fields,callback):
        w=tk.Toplevel(self.root);w.title(title);w.geometry('540x'+str(220+max(0,len(fields)-1)*70));w.configure(bg=PANEL);w.transient(self.root);vs=[]
        for label,value,multi in fields:
            self.label(label,10,DIM,True,w).pack(anchor='w',padx=14,pady=(8,3))
            if multi:
                e=tk.Text(w,height=5,bg='#0d1017',fg=TEXT,insertbackground=ACCENT,wrap='word',font=(FONT,10));e.insert('1.0',str(value));e.pack(fill='both',expand=True,padx=14);vs.append(lambda e=e:e.get('1.0','end-1c'))
            else:
                v=tk.StringVar(value=str(value));ttk.Entry(w,textvariable=v).pack(fill='x',padx=14);vs.append(v.get)
        def save():
            try:callback(*[v() for v in vs]);w.destroy()
            except Exception as e:messagebox.showerror(title,str(e),parent=w)
        self.primary(w,'Сохранить',save).pack(fill='x',padx=14,pady=12)
    def projects_page(self,p):
        try:
            self.label('Проект = цель, чек-лист, связанные файлы и рабочее время.',10,DIM,False,p).pack(anchor='w',padx=5,pady=3)
            panes=tk.PanedWindow(p,orient='horizontal',bg=EDGE,sashwidth=5,bd=0);panes.pack(fill='both',expand=True)
            l=tk.Frame(panes,bg=PANEL);r=tk.Frame(panes,bg=PANEL);panes.add(l,minsize=230,width=330);panes.add(r,minsize=350)
            pt=self.gridtree(l,('Проект','Готово'),(210,70));self.label('ШАГИ / ПРИОРИТЕТ',9,DIM,True,r).pack(anchor='w',padx=5)
            st=self.gridtree(r,('Шаг','Приоритет','Статус'),(260,80,90),5);goal=self.label('Выбери проект',10,TEXT,False,r,wraplength=450,justify='left');goal.pack(fill='x',padx=5)
            self.label('СВЯЗАННЫЕ ФАЙЛЫ И ПАПКИ',9,DIM,True,r).pack(anchor='w',padx=5,pady=(5,0));lt=self.gridtree(r,('Ресурс','Путь'),(160,280),3)
            def refresh():
                self.table_rows(pt,[(a['id'],(a['title'],f"{a['completed']}/{a['total']}")) for a in hub.projects()]);sel=self.select_id(pt)
                if not sel and pt.get_children():pt.selection_set(pt.get_children()[0]);sel=self.select_id(pt)
                if sel:
                    record=next((x for x in hub.projects() if x['id']==sel),None);goal.configure(text=record['goal'] or 'Цель не указана' if record else '')
                    self.table_rows(st,[(x['id'],(x['title'],x['priority'],'Готово' if x['done'] else 'Открыт')) for x in hub.steps(sel)]);self.table_rows(lt,[(x['id'],(x['label'],x['path'])) for x in hub.links(sel)])
                else:self.table_rows(st,[]);self.table_rows(lt,[]);goal.configure(text='Выбери проект')
            def create():self.edit_dialog('Новый проект',[('Название','',False),('Цель','',True)],lambda a,b:(hub.project(a,b),refresh()))
            def edit():
                i=self.select_id(pt);a=next((x for x in hub.projects() if x['id']==i),None)
                if a:self.edit_dialog('Редактировать проект',[('Название',a['title'],False),('Цель',a['goal'],True)],lambda n,g:(hub.edit_project(i,n,g),refresh()))
            def add_step():
                i=self.select_id(pt)
                if i:self.edit_dialog('Новый шаг',[('Что сделать','',False),('Приоритет (1 высокий, 3 низкий)','2',False)],lambda a,b:(hub.step(i,a,int(b)),refresh()))
            def attach(folder=False):
                i=self.select_id(pt)
                if i:
                    path=(filedialog.askdirectory if folder else filedialog.askopenfilename)(parent=self.root)
                    if path:self.ui_action(lambda:hub.link(i,path),refresh)
            def open_link():
                i=self.select_id(lt);p=next((x['path'] for x in hub.links(self.select_id(pt)) if x['id']==i),None) if i else None
                if p and messagebox.askyesno('Ресурс','Открыть выбранный ресурс?\n'+p,parent=self.root,default='no'):self.open_path(Path(p))
            def remove_project():
                i=self.select_id(pt)
                if i and messagebox.askyesno('Удалить проект','Удалить проект, чек-лист и ссылки? Исходные файлы и рабочие сессии останутся.',parent=self.root,default='no'):self.ui_action(lambda:hub.write('DELETE FROM projects WHERE id=?',(i,)),refresh)
            self.actions(l,[('+ Проект',create),('Изменить',edit),('Удалить',remove_project)]);self.actions(l,[('Начать сессию',lambda:self.ui_action(lambda:hub.session_start(pt.item(pt.selection()[0],'values')[0],self.select_id(pt))) if pt.selection() else None)])
            self.actions(r,[('+ Шаг',add_step),('Готово / вернуть',lambda:self.ui_action(lambda:hub.toggle_step(self.select_id(st)),refresh) if st.selection() else None)])
            self.actions(r,[('+ Файл',lambda:attach()),('+ Папка',lambda:attach(True)),('Открыть',open_link),('Убрать ссылку',lambda:self.ui_action(lambda:hub.write('DELETE FROM links WHERE id=?',(self.select_id(lt),)),refresh) if lt.selection() else None)])
            pt.bind('<<TreeviewSelect>>',lambda e:refresh_detail());st.bind('<Double-1>',lambda e:self.ui_action(lambda:hub.toggle_step(self.select_id(st)),refresh) if st.selection() else None);lt.bind('<Double-1>',lambda e:open_link())
            def refresh_detail():
                i=self.select_id(pt)
                if i:
                    record=next((x for x in hub.projects() if x['id']==i),None);goal.configure(text=record['goal'] or 'Цель не указана' if record else '')
                    self.table_rows(st,[(x['id'],(x['title'],x['priority'],'Готово' if x['done'] else 'Открыт')) for x in hub.steps(i)]);self.table_rows(lt,[(x['id'],(x['label'],x['path'])) for x in hub.links(i)])
            refresh()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.projects_page', _ul2_error)
            raise
    def time_page(self,p):
        try:
            label=self.label('Рабочая сессия: —',17,ACCENT,True,p);label.pack(anchor='w',padx=5,pady=6)
            def start():
                name=simpledialog.askstring('Рабочая сессия','Чем занимаешься?',initialvalue='Работа',parent=self.root)
                if name:self.ui_action(lambda:hub.session_start(name),refresh)
            self.actions(p,[('Начать сессию',start),('Завершить',lambda:self.ui_action(hub.session_stop,refresh)),('Таймеры и Pomodoro',lambda:self.open_nexus('Планировщик')),('Календарь',lambda:self.navigate('CALENDAR'))])
            self.label('ЕЖЕДНЕВНЫЕ ПРИВЫЧКИ',10,DIM,True,p).pack(anchor='w',padx=5,pady=3);ht=self.gridtree(p,('Привычка','Сегодня','Серия дней','7 дней'),(230,90,90,90),4)
            def add():
                name=simpledialog.askstring('Привычка','Название',parent=self.root)
                if name:self.ui_action(lambda:hub.habit(name),refresh)
            self.actions(p,[('+ Привычка',add),('Отметить / отменить',lambda:self.ui_action(lambda:hub.mark_habit(self.select_id(ht)),refresh) if ht.selection() else None)])
            self.label('ИСТОРИЯ СЕССИЙ',10,DIM,True,p).pack(anchor='w',padx=5);st=self.gridtree(p,('Сессия','Начало','Время','Статус'),(220,160,100,100),4)
            def refresh():
                self.table_rows(ht,[(h['id'],(h['title'],'Да' if h['done'] else 'Нет',h['streak'],f"{h['week']}/7")) for h in hub.habits()]);ss=hub.sessions();self.table_rows(st,[(x['id'],(x['title'],datetime.fromtimestamp(x['start']).strftime('%d.%m %H:%M'),fmt(hub.session_seconds(x)),'Активна' if x['finish'] is None else 'Готово')) for x in ss]);update_clock()
            def update_clock():
                x=self.hub_data.get('active');label.configure(text=('Рабочая сессия: '+x['title']+'  '+fmt(hub.session_seconds(x))) if x else 'Рабочая сессия: нет активной')
            ht.bind('<Double-1>',lambda e:self.ui_action(lambda:hub.mark_habit(self.select_id(ht)),refresh) if ht.selection() else None);self.hub_visible_refresh=update_clock;refresh()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.time_page', _ul2_error)
            raise
    def vault_page(self,p):
        try:
            self.label('Импортируй текстовые файлы. Содержимое хранится локально; запрос к ИИ только по твоему действию.',10,DIM,False,p,wraplength=780,justify='left').pack(anchor='w',padx=5)
            row=tk.Frame(p,bg=PANEL);row.pack(fill='x',padx=5,pady=5);q=tk.StringVar();entry=ttk.Entry(row,textvariable=q);entry.pack(side='left',fill='x',expand=True);tree=self.gridtree(p,('Документ','Источник / фрагмент'),(200,510),5)
            output=self.textarea(p,False,6)
            def refresh():self.table_rows(tree,[(x['id'],(x['title'],x['source'])) for x in hub.documents()])
            def search():self.ui_action(lambda:self.table_rows(tree,[(x[1],(x[2],x[3].replace('\n',' '))) for x in hub.search(q.get())])) if q.get().strip() else refresh()
            def read():
                if tree.selection():
                    x=hub.document(self.select_id(tree));self.output(output,x['body'][:24000] if x else '')
            def imports():
                paths=filedialog.askopenfilenames(parent=self.root,title='Импорт текстовых файлов')
                if not paths:return
                if not messagebox.askyesno('Импорт','Скопировать текст выбранных файлов в локальную базу ULTRON?',parent=self.root,default='no'):return
                for path in paths:self.ui_action(lambda f=path:hub.doc_import(f))
                refresh()
            def ai():
                if not tree.selection():return
                x=hub.document(self.select_id(tree));text=x['body'][:24000];self.open_nexus('AI Lab');self.ai_input.delete('1.0','end');self.ai_input.insert('1.0',text)
            def remove():
                if tree.selection() and messagebox.askyesno('Удалить копию','Удалить только импортированный текст? Исходный файл останется.',parent=self.root,default='no'):hub.write('DELETE FROM docs WHERE id=?',(self.select_id(tree),));refresh();self.output(output,'')
            self.button(row,'Найти',search).pack(side='left',padx=4);entry.bind('<Return>',lambda e:search());tree.bind('<<TreeviewSelect>>',lambda e:read());self.actions(p,[('+ Импорт',imports),('Все документы',refresh),('В AI Lab',ai),('Удалить копию',remove),('Старые заметки',lambda:self.navigate('KNOWLEDGE'))]);refresh()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.vault_page', _ul2_error)
            raise
    def missions_page(self,p):
        try:
            self.label('Безопасные сценарии: создать задачу, заметку или таймер. Каждый запуск подтверждается.',10,DIM,False,p,wraplength=760,justify='left').pack(anchor='w',padx=5,pady=3)
            t=self.gridtree(p,('Сценарий','Шагов'),(320,80),4);out=self.textarea(p,False,7)
            def refresh():self.table_rows(t,[(x['id'],(x['title'],len(hub.parse_mission(x['steps'])))) for x in hub.missions()])
            def current():return next((x for x in hub.missions() if x['id']==self.select_id(t)),None)
            def create():
                self.edit_dialog('Создать сценарий',[('Название','Рабочий старт',False),('Шаги: note|название|текст; task|название|дата; timer|название|минуты','note|План|Записать цель дня\ntimer|Фокус|25',True)],lambda n,body:(hub.mission(n,body),refresh()))
            def preview():
                x=current()
                if x:self.output(out,'ПРЕДПРОСМОТР — ничего не выполнено\n\n'+'\n'.join(f'{i+1}. {a}: {b} — {c}' for i,(a,b,c) in enumerate(hub.parse_mission(x['steps']))))
            def run():
                x=current()
                if not x:return
                preview()
                if messagebox.askyesno('Выполнить сценарий',f"Запустить «{x['title']}» ({len(hub.parse_mission(x['steps']))} действий)? Уже выполненные шаги при остановке сохраняются.",parent=self.root,default='no'):self.hub_job(lambda ev:hub.run_mission(x['id'],ev),out)
            self.actions(p,[('+ Сценарий',create),('Предпросмотр',preview),('Запустить',run),('Стоп',self.hub_cancel.set),('Журнал',lambda:self.output(out,'\n\n'.join(x['at']+'  '+x['title']+'\n'+x['result'] for x in hub.mission_runs()) or 'Пока нет запусков')),('Старые сценарии',lambda:self.navigate('WORKFLOWS'))]);refresh()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.missions_page', _ul2_error)
            raise
    def chat_page(self,p):
        try:
            top=self.actions(p,[('Начать разговор',lambda:self.submit('режим живого общения')),('Остановить',self.stop_all)])
            self.label('Поиск:',9,DIM,True,top).pack(side='left',padx=(10,2));self.chat_filter=tk.StringVar();ttk.Entry(top,textvariable=self.chat_filter,width=18).pack(side='left',fill='x',expand=True)
            self.chatbox=self.text_area(p);self.chatbox.tag_configure('human',foreground=ACCENT,font=(FONT,10,'bold'));self.chatbox.tag_configure('assistant',foreground=MINT,font=(FONT,10,'bold'));self.chatbox.tag_configure('body',foreground=TEXT,font=(FONT,11))
            self.chat_filter.trace_add('write',lambda *a:self.refresh_chat())
            def last():return str(self.j.last_reply or next((x[2] for x in reversed(self.history) if x[1]=='JARVIS'),''))
            def copy_last():
                v=last()
                if v:self.root.clipboard_clear();self.root.clipboard_append(v)
            def export():
                text='\n\n'.join(f'{t}  {n}\n{v}' for t,n,v in self.history)
                if text:self.ui_action(lambda:messagebox.showinfo('Экспорт',str(hub.export_report(text,'chat')),parent=self.root))
            def note():
                v=last()
                if v:self.edit_dialog('Ответ → заметка',[('Название','Ответ ULTRON',False),('Текст',v,True)],lambda a,b:data.add_note(hub.clean(a,160),hub.clean(b,20000)))
            self.actions(p,[('Копировать ответ',copy_last),('Экспорт диалога',export),('Ответ → заметка',note),('Голосовые модели',lambda:self.navigate('U_VOICE'))]);self.refresh_chat()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.chat_page', _ul2_error)
            raise
    def refresh_chat(self):
        try:
            if not hasattr(self,'chat_filter') or not hasattr(self,'chatbox') or not self.chatbox.winfo_exists():return
            q=self.chat_filter.get().casefold();w=self.chatbox;w.configure(state='normal');w.delete('1.0','end')
            for t,n,v in self.history:
                if q and q not in (str(n)+' '+str(v)).casefold():continue
                assistant=n=='JARVIS';w.insert('end',f"{t}   {'ULTRON' if assistant else n}\n",'assistant' if assistant else 'human');w.insert('end',str(v)+'\n\n','body')
            if w.index('end-1c')=='1.0':w.insert('end','Нет сообщений для отображения.')
            w.configure(state='disabled');w.see('end')
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.refresh_chat', _ul2_error)
            raise
    def voice_page(self,p):
        try:
            self.label('Непрерывный разговор • распознавание • нейроголос',11,DIM,True,p).pack(anchor='w',padx=5,pady=5)
            out=self.textarea(p,False,7)
            def status(ev):
                import importlib.util
                root=hub.ROOT;models=root/'ultron_models';voice=models/'ru_RU-ruslan-medium.onnx';wh=root/'live_voice_models'/'whisper'/'model.bin';start=(root/'mark2_start.py').read_text(encoding='utf-8-sig');
                return '\n'.join(['Движок разговора: '+self.model,'Qwen dialogue: '+('установлен' if 'qwen3:4b-instruct' in self.models else 'не найден / список ещё не обновлён'),'Whisper: '+('веса найдены' if wh.is_file() else 'веса не найдены'),'Ruslan: '+('веса найдены' if voice.is_file() else 'веса не найдены'),'Piper: '+('модуль найден' if importlib.util.find_spec('piper') else 'модуль отсутствует'),'VOICE LIVE: '+('hook найден' if 'live_voice_apply' in start else 'не активирован'),'Наличие файлов не доказывает успешное распознавание/синтез.'])
            self.actions(p,[('Проверить компоненты',lambda:self.hub_job(status,out)),('Восстановить / установить голос',self.install_voice),('Параметры микрофона',self.j.show_settings)])
            self.actions(p,[('Начать разговор',lambda:self.submit('режим живого общения')),('Хватит',self.stop_all),('Настройки моделей',self.settings),('Профиль голоса',self.voice_profile),('Старые AI-настройки',lambda:self.navigate('AI CORE'))])
            self.label('Восстановление скачивает отсутствующие зависимости и модели. После успеха перезапусти приложение. Остальной интерфейс и данные не меняются.',10,DIM,False,p,wraplength=760,justify='left').pack(anchor='w',padx=5,pady=8)
            self.output(out,'Нажми «Проверить компоненты». Голос работает с Qwen, Whisper и Piper при наличии VOICE LIVE; не создаёт вторую копию микрофонного потока.')
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.voice_page', _ul2_error)
            raise
    def voice_profile(self):
        import voice_live as v
        cfg=v.settings();w=tk.Toplevel(self.root);w.title('Голосовой профиль');w.geometry('510x365');w.configure(bg=PANEL);w.transient(self.root)
        chat=tk.BooleanVar(value=cfg['chat']);whisper=tk.BooleanVar(value=cfg['whisper']);voice=tk.StringVar(value=cfg['voice']);keep=tk.StringVar(value=cfg['keep_alive']);model=tk.StringVar(value=cfg['model'])
        for text,var in [('Разговорный Qwen в активном диалоге',chat),('Уточнение тихой / неуверенно распознанной речи Whisper',whisper)]:ttk.Checkbutton(w,text=text,variable=var).pack(anchor='w',padx=14,pady=7)
        for title,var,vals in [('Голос (ruslan / original)',voice,('ruslan','original')),('Разговорная модель',model,(v.MODEL,'qwen3:1.7b')),('Время удержания модели в памяти',keep,('0s','45s','2m'))]:
            self.label(title,9,DIM,True,w).pack(anchor='w',padx=14,pady=(4,1));ttk.Combobox(w,textvariable=var,values=vals,state='readonly').pack(fill='x',padx=14)
        def save():
            path=v.CONFIG;temp=path.with_suffix('.ultron.tmp');temp.write_text(json.dumps({'chat':chat.get(),'whisper':whisper.get(),'voice':voice.get(),'keep_alive':keep.get(),'model':model.get()},ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path);w.destroy()
        self.primary(w,'Сохранить',save).pack(fill='x',padx=14,pady=12)
    def install_voice(self):
        if os.name!='nt':messagebox.showinfo('VOICE','Установка рассчитана на Windows.',parent=self.root);return
        if messagebox.askyesno('VOICE LIVE','Закрой ULTRON после запуска установщика. Установить/проверить Qwen, Whisper и недостающий Piper? Возможна загрузка нескольких ГБ.',parent=self.root,default='no'):
            self.stop_all();subprocess.Popen([sys.executable,str(hub.ROOT/'ultron_voice_setup.py'),'--project',str(hub.ROOT)],cwd=str(hub.ROOT),creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0));self.j.close()
    def health_page(self,p):
        try:
            self.label('Диагностика, резервное копирование и контроль данных',11,DIM,True,p).pack(anchor='w',padx=5,pady=4);out=self.textarea(p,False,9)
            def diagnostic(ev):
                data=s.system_extended();return str(data)+'\n\n'+ace_only.status()+'\n\nULTRON DB: '+str(hub.DB)
            def backup(ev):
                p=hub.backup();return f'Копия сохранена: {p}\nПроверено баз: {hub.verify_backup(p)}'
            def verify():
                f=filedialog.askopenfilename(parent=self.root,filetypes=[('ZIP','*.zip')]);
                if f:self.hub_job(lambda ev:f'Целостность подтверждена: {hub.verify_backup(f)} баз',out)
            self.actions(p,[('Диагностика',lambda:self.hub_job(diagnostic,out)),('Резервная копия',lambda:self.hub_job(backup,out)),('Проверить копию',verify),('Стоп',self.hub_cancel.set)])
            self.actions(p,[('Системные инструменты',lambda:self.open_nexus('Система')),('Файлы',lambda:self.open_nexus('Файлы')),('Папка экспорта',lambda:self.open_path(hub.EXPORT) if hub.EXPORT.exists() else None)])
            self.output(out,'Резервная копия включает локальные базы ULTRON, задач MARK III и инструментов MARK IV, если они существуют. Веса моделей, секреты, аудио и старые базы диалога в неё не входят.')
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.health_page', _ul2_error)
            raise
    def open_path(self,path):
        p=Path(path).resolve(strict=True)
        if os.name=='nt':os.startfile(str(p))
        else:subprocess.Popen(['xdg-open',str(p)])
    def beat_tab(self,p):
        try:
            super().beat_tab(p)
            # Additional management strip on the unified ACE-only page.
            self.beat_search=tk.StringVar();self.beat_favorite=tk.BooleanVar(value=False);row=tk.Frame(p,bg=PANEL);row.pack(fill='x',padx=10,pady=(2,6))
            self.label('Поиск:',9,DIM,True,row).pack(side='left');ttk.Entry(row,textvariable=self.beat_search,width=18).pack(side='left',fill='x',expand=True,padx=5)
            ttk.Checkbutton(row,text='Избранное',variable=self.beat_favorite,command=lambda:self.refresh_beats(cached=True)).pack(side='left')
            self.button(row,'Оценка / теги',self.beat_details).pack(side='left',padx=2);self.button(row,'Сохранить пресет',self.save_music_preset).pack(side='left',padx=2);self.button(row,'Загрузить пресет',self.load_music_preset).pack(side='left',padx=2)
            self.beat_search.trace_add('write',self.schedule_beat_filter);self.refresh_beats();self.button(row,'Стоп ИИ',lambda:self.mark4_cancel.set()).pack(side='right',padx=2)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.beat_tab', _ul2_error)
            raise
    def schedule_beat_filter(self,*args):
        if self._beat_search_task:self.root.after_cancel(self._beat_search_task)
        def apply():
            self._beat_search_task=None
            if self.page=='BEAT STUDIO':self.refresh_beats(cached=True)
        self._beat_search_task=self.root.after(150,apply)

    def create_music(self,variation=False):
        try:
            running=self.mark4_running;super().create_music(variation)
            if not running and self.mark4_running:self.beat_started=time.monotonic()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.create_music', _ul2_error)
            raise
    def refresh_beats(self,cached=False):
        try:
            if self.beat_search is None:return super().refresh_beats()
            if not cached or not hasattr(self,'_beat_index'):
                items=music.list_music()
                self.beat_paths={str(r['folder']):r['folder'] for r in items}
                self.music_meta={str(r['folder']):r for r in items}
                meta_all={r['folder']:r for r in hub.rows('SELECT * FROM beat_meta')}
                self._beat_index=(items,meta_all)
            items,meta_all=self._beat_index
            q=self.beat_search.get().casefold();fav=self.beat_favorite.get();out=[]
            for r in items:
                path=r['folder'];meta=meta_all.get(str(path.resolve()),{'title':'','rating':0,'tags':'','favorite':0});title=meta['title'] or path.name;values=[title,r['engine'],str(r['bpm']),r['length'],r['project']]
                if (fav and not meta['favorite']) or (q and q not in (title+' '+meta['tags']+' '+' '.join(values)).casefold()):continue
                values[0]=('★ ' if meta['favorite'] else '')+title+('  ['+str(meta['rating'])+'/5]' if meta['rating'] else '');out.append((str(path),values))
            self.sync_tree(self.beat_tree,out)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.refresh_beats', _ul2_error)
            raise
    def beat_details(self):
        folder=self.selected_beat()
        if not folder:return
        # selected_beat returns the folder (not an arbitrary user-entered path).
        meta=hub.beat_meta(folder)
        self.edit_dialog('Информация о бите',[('Название',meta['title'],False),('Оценка 0–5',meta['rating'],False),('Теги',meta['tags'],False),('Избранное (1 да, 0 нет)',meta['favorite'],False)],lambda a,b,c,d:(hub.beat_save(folder,a,int(b),c,d=='1'),self.refresh_beats()))
    def save_music_preset(self):
        title=simpledialog.askstring('Пресет','Название',parent=self.root)
        if not title:return
        f={k:v.get() for k,v in self.music_fields.items()};recipe={'genre':f['Жанр'],'bpm':f['BPM'],'length':f['Длительность'],'mood':f['Настроение'],'prompt':self.music_prompt.get('1.0','end-1c'),'key':self.music_settings['key'].get()};self.ui_action(lambda:hub.preset_save(title,recipe))
    def load_music_preset(self):
        vals={x['title']:json.loads(x['recipe']) for x in hub.presets()}
        if not vals:messagebox.showinfo('Пресеты','Сначала сохрани настройки.',parent=self.root);return
        w=tk.Toplevel(self.root);w.title('Пресеты');w.geometry('360x180');w.configure(bg=PANEL);v=tk.StringVar(value=next(iter(vals)));ttk.Combobox(w,textvariable=v,values=list(vals),state='readonly').pack(fill='x',padx=12,pady=14)
        def load():
            r=vals[v.get()]
            for k,j in [('Жанр','genre'),('BPM','bpm'),('Длительность','length'),('Настроение','mood')]:self.music_fields[k].set(r[j])
            self.music_settings['key'].set(r['key']);self.music_prompt.delete('1.0','end');self.music_prompt.insert('1.0',r['prompt']);w.destroy()
        self.primary(w,'Применить',load).pack(fill='x',padx=12,pady=5)
    def hub_job(self,fn,out):
        if self.hub_busy:messagebox.showinfo('ULTRON','Инструмент уже работает.',parent=self.root);return
        self.hub_busy=True;self.hub_cancel.clear();self.output(out,'Выполняется…')
        def work():
            try:r=fn(self.hub_cancel)
            except Exception as e:r='Ошибка: '+str(e)
            self.hub_queue.put(('job',(out,str(r))))
        threading.Thread(target=work,daemon=True,name='Ultron task').start()
    def hub_tick(self):
        try:
            if self.j.closed.is_set():return
            try:
                for _ in range(16):
                    try:k,v=self.hub_queue.get_nowait()
                    except queue.Empty:break
                    if k=='job':
                        self.hub_busy=False;out,report=v
                        if out.winfo_exists():self.output(out,report)
                        self.feed.appendleft(('ULTRON','Инструмент завершён'))
                    elif k=='summary':
                        self.hub_polling=False;self.hub_data=v
                        for key,label in self.hub_tiles.items():
                            value=str(v.get(key,'—'))
                            if str(label.cget('text'))!=value:label.configure(text=value)
                if self.page in ('COMMAND CENTER','U_TIME') and not self.hub_polling and time.monotonic()-self.hub_updated>3:
                    self.hub_updated=time.monotonic();self.hub_polling=True
                    def poll():
                        try:self.hub_queue.put(('summary',hub.summary()))
                        except Exception:self.hub_queue.put(('summary',{}))
                    threading.Thread(target=poll,daemon=True).start()
                if self.beat_started is not None:
                    if self.mark4_running:self.nexus_status.set('Генерация / экспорт • '+fmt(time.monotonic()-self.beat_started))
                    else:self.beat_started=None
                if self.page=='U_TIME' and self.hub_visible_refresh:self.hub_visible_refresh()
            except tk.TclError:pass
            finally:
                if not self.j.closed.is_set():self.root.after(500,self.hub_tick)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.hub_tick', _ul2_error)
            raise
    def refresh_status(self):
        try:
            super().refresh_status();self.talk.configure(text='ULTRON  /  '+self.j.state_text.get()[:65]);self.lastline.configure(text=self.lastline.cget('text').replace('JARVIS  /','ULTRON  /',1));self.highlight(self.page)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('ultron_ui.Dashboard.refresh_status', _ul2_error)
            raise
    def stop_all(self):
        self.hub_cancel.set();super().stop_all()
    def close(self):
        self.hub_cancel.set();super().close()
