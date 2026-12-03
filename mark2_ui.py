"""HUD panel attached to original UI. Tk operations remain on the main thread."""
from __future__ import annotations
import math, queue, threading, time, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from collections import deque
import mark2_services as svc
BG='#09131f';PANEL='#102334';EDGE='#285069';CYAN='#54d8ed';MUTED='#8aa8ba';WHITE='#e1f4fb'
class Dashboard:
    def __init__(self,j):
        self.j=j;self.root=j.root;self.q=queue.Queue(maxsize=32);self.history=deque(maxlen=80);self.metrics={};self.model='BASE';self.models=[];self.tray=None;self.tick=0;self.warned=False;self.last_health='';self.remote=None
        r=self.root;r.title('J.A.R.V.I.S. // MARK II');r.geometry('1000x760');r.minsize(910,740);r.resizable(True,True)
        original=next(w for w in r.winfo_children() if w.winfo_manager()=='pack')
        self.panel=tk.Frame(r,bg=BG,width=318,highlightthickness=1,highlightbackground=EDGE);self.panel.pack(side='left',fill='y',before=original,padx=(12,0),pady=12);self.panel.pack_propagate(False)
        original.pack_configure(side='left',fill='both',expand=True)
        self.label('J.A.R.V.I.S.',22,CYAN,bold=True).pack(anchor='w',padx=16,pady=(15,0));self.label('MARK II  /  ULTRON CORE',10,MUTED).pack(anchor='w',padx=16)
        self.canvas=tk.Canvas(self.panel,width=294,height=188,bg=BG,highlightthickness=0);self.canvas.pack(pady=(8,0))
        self.state=self.label('ПОДКЛЮЧЕНИЕ',10,CYAN,bold=True);self.state.pack(pady=(0,8))
        self.model_label=self.label('AI • BASE',10,MUTED);self.model_label.pack(pady=(0,8))
        stats=tk.Frame(self.panel,bg=BG);stats.pack(fill='x',padx=16)
        self.bars={}
        for k,title in [('cpu','CPU'),('ram','RAM'),('gpu','GPU')]:
            row=tk.Frame(stats,bg=BG);row.pack(fill='x',pady=2)
            self.label(title,10,WHITE,parent=row).pack(side='left');val=self.label('—',10,CYAN,parent=row);val.pack(side='right')
            bar=tk.Canvas(stats,height=5,bg=PANEL,highlightthickness=0);bar.pack(fill='x',pady=(0,3));self.bars[k]=(val,bar)
        self.temp=self.label('Температура: —',9,MUTED);self.temp.pack(anchor='w',padx=16,pady=(3,8))
        self.label('ПРОТОКОЛЫ',9,MUTED,bold=True).pack(anchor='w',padx=16,pady=(5,4))
        grid=tk.Frame(self.panel,bg=BG);grid.pack(fill='x',padx=16)
        for i,(label,cmd) in enumerate([('GAMING','протокол гейминг'),('GUARDIAN','протокол страж'),('GENIUS','протокол гений'),('PHOENIX','протокол феникс'),('ARCHITECT','протокол архитектор'),('NIGHT','протокол ночь')]):
            b=self.button(grid,label,lambda c=cmd:j.submit(c));b.grid(row=i//2,column=i%2,sticky='ew',padx=2,pady=2)
        grid.columnconfigure(0,weight=1);grid.columnconfigure(1,weight=1)
        self.button(self.panel,'VISION • анализ экрана',self.vision).pack(fill='x',padx=16,pady=(10,3))
        self.button(self.panel,'Модели и настройки MARK II',self.settings).pack(fill='x',padx=16,pady=3)
        self.button(self.panel,'История / сохранённые протоколы',self.show_history).pack(fill='x',padx=16,pady=3)
        self.button(self.panel,'Свернуть в трей',self.hide).pack(fill='x',padx=16,pady=3)
        threading.Thread(target=self.worker,daemon=True,name='Mark2 metrics').start();self.root.after(120,self.update)
        self.remote=svc.Remote(j.closed,lambda s:self.post(('remote',s)),lambda:svc.stats_text(self.metrics));threading.Thread(target=self.remote.run,daemon=True,name='Mark2 remote').start()
    def label(self,text,size=10,color=WHITE,bold=False,parent=None):return tk.Label(parent or self.panel,text=text,bg=BG,fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'),bd=0)
    def button(self,parent,text,command):return tk.Button(parent,text=text,command=command,bg=PANEL,fg=WHITE,activebackground=EDGE,activeforeground=CYAN,relief='flat',bd=0,pady=6,font=('Segoe UI',9,'bold'),cursor='hand2')
    def post(self,value):
        try:self.q.put_nowait(value)
        except queue.Full:pass
    def worker(self):
        count=0
        while not self.j.closed.is_set():
            self.post(('metrics',svc.stats()))
            if count%4==0:
                try:self.post(('models',svc.tags()))
                except Exception:self.post(('models',[]))
            count+=1;self.j.closed.wait(2.5)
    def record(self,name,text):self.history.append((time.strftime('%H:%M:%S'),name,str(text)[:2500]))
    def animate(self):
        c=self.canvas;c.delete('all');self.tick+=1;cx,cy=147,92;j=self.j
        if j.generating.is_set():color='#b3a5ff';state='ОБРАБОТКА ЗАПРОСА'
        elif j.speaking.is_set():color=CYAN;state='ГОЛОСОВОЙ ОТВЕТ'
        elif j.busy and not j.listening:color='#ffd089';state='ВЫПОЛНЕНИЕ'
        elif j.listening and getattr(j,'_live_active',None) and j._live_active.is_set():color='#72e7ae';state='ДИАЛОГ АКТИВЕН'
        elif j.listening:color=CYAN;state='ОЖИДАНИЕ ИМЕНИ'
        else:color=MUTED;state='ГОТОВ / ПАУЗА'
        for radius in (76,65,48,30):c.create_oval(cx-radius,cy-radius,cx+radius,cy+radius,outline=EDGE,width=1)
        for i in range(24):
            angle=i*math.pi/12;c.create_line(cx+80*math.cos(angle),cy+80*math.sin(angle),cx+85*math.cos(angle),cy+85*math.sin(angle),fill=EDGE)
        for i,r in enumerate((76,65,48)):
            c.create_arc(cx-r,cy-r,cx+r,cy+r,start=(self.tick*(2+i)*(1 if i%2==0 else -1)+i*91)%360,extent=100-i*15,style='arc',outline=color,width=3 if i==0 else 2)
        for i in range(9):
            x=cx+(i-4)*9;h=5+(14*(1-abs(i-4)/5)*(1+math.sin(self.tick/2+i*.7)) if j.speaking.is_set() or j.generating.is_set() or j.listening else 0);c.create_line(x,cy-h/2,x,cy+h/2,fill=color,width=3,capstyle='round')
        self.state.configure(text=self.last_health or state,fg='#ff9f70' if self.last_health else color)
        self.model_label.configure(text=('AI • '+self.model)[:40])
    def update(self):
        if self.j.closed.is_set():return
        self.animate()
        for _ in range(32):
            try:k,d=self.q.get_nowait()
            except queue.Empty:break
            if k=='metrics':
                self.metrics=d
                for key,(val,bar) in self.bars.items():
                    v=d.get(key);val.configure(text='—' if v is None else str(v)+'%');bar.delete('all');bar.create_rectangle(0,0,max(0,bar.winfo_width()*min(100,max(0,v or 0))/100),5,fill=CYAN,outline='')
                self.temp.configure(text='CPU '+(str(d['cpu_temp'])+' °C' if d.get('cpu_temp') is not None else '—')+'  ·  GPU '+(str(d['gpu_temp'])+' °C' if d.get('gpu_temp') is not None else '—'))
                hot=svc.config()['guardian'] and ((d.get('gpu_temp') or 0)>=88 or (d.get('cpu_temp') or 0)>=95)
                if hot and not self.warned:self.record('GUARDIAN','Высокая температура: '+svc.stats_text(d));self.warned=True;self.last_health='ВНИМАНИЕ: высокая температура'
                elif not hot:self.warned=False;self.last_health=''
                if self.last_health:self.state.configure(text=self.last_health,fg='#ff9f70')
            elif k=='models':self.models=d
            elif k=='model':self.model=d
            elif k=='tray_ready':self.root.withdraw()
            elif k=='show':self.root.deiconify();self.root.lift()
            elif k=='exit':self.j.close();return
            elif k=='remote':
                if self.j.busy and not self.j.listening:self.record('REMOTE','Запрос '+d+' отклонён: занят.');continue
                if messagebox.askyesno('MARK II — телефон','Выполнить запрос с телефона: '+d+'?',parent=self.root,default='no'):
                    self.j.submit({'guardian':'протокол страж','gaming':'протокол гейминг','night':'протокол ночь'}[d])
        self.root.after(120,self.update)
    def vision(self):
        if self.j.busy and not self.j.listening:return
        if not messagebox.askyesno('VISION','Свернуть JARVIS и передать снимок основного экрана локальной модели Ollama?',parent=self.root,default='no'):return
        self.root.iconify();self.root.after(700,lambda:self.j.submit('что на экране'))
    def show_history(self):
        w=tk.Toplevel(self.root);w.title('MARK II — история');w.geometry('640x480');box=tk.Text(w,wrap='word',font=('Segoe UI',10));box.pack(fill='both',expand=True,padx=10,pady=10)
        box.insert('end','ИСТОРИЯ СЕАНСА\n\n'+'\n\n'.join(f'{t}  {n}: {s}' for t,n,s in self.history));box.configure(state='disabled')
        try:names=self.j.dialogue.memory.shortcut_names()
        except Exception:names=[]
        frame=ttk.Frame(w);frame.pack(fill='x',padx=10,pady=8)
        ttk.Label(frame,text='Сохранённые навыки:').pack(side='left');v=tk.StringVar();combo=ttk.Combobox(frame,state='readonly',values=names,textvariable=v);combo.pack(side='left',fill='x',expand=True,padx=5)
        ttk.Button(frame,text='Запустить',command=lambda:self.j.submit('навык '+v.get()) if v.get() else None).pack(side='right')
    def settings(self):
        w=tk.Toplevel(self.root);w.title('MARK II — настройки');w.geometry('620x560');w.transient(self.root);cfg=svc.config();f=ttk.Frame(w,padding=16);f.pack(fill='both',expand=True);fields={}
        ttk.Label(f,text='Модели Ollama (пусто = основная модель; VISION выключен)',wraplength=550).pack(anchor='w',pady=5)
        for key,label in [('fast','FAST • быстрые вопросы'),('reason','REASON • сложные вопросы'),('code','CODE • программирование'),('vision','VISION • мультимодальная модель')]:
            ttk.Label(f,text=label).pack(anchor='w');v=tk.StringVar(value=cfg[key]);fields[key]=v;ttk.Combobox(f,textvariable=v,values=['']+self.models).pack(fill='x',pady=(0,6))
        row=ttk.Frame(f);row.pack(fill='x',pady=4);ttk.Label(row,text='Маршрутизация').pack(side='left');fields['mode']=tk.StringVar(value=cfg['mode']);ttk.Combobox(row,textvariable=fields['mode'],values=['auto','fast','reason','code'],state='readonly',width=12).pack(side='right')
        fields['guardian']=tk.BooleanVar(value=cfg['guardian']);ttk.Checkbutton(f,text='GUARDIAN • предупреждения о температуре',variable=fields['guardian']).pack(anchor='w')
        fields['architect']=tk.StringVar(value=cfg['architect']);row=ttk.Frame(f);row.pack(fill='x',pady=5);ttk.Entry(row,textvariable=fields['architect']).pack(side='left',fill='x',expand=True);ttk.Button(row,text='Skill…',command=lambda:fields['architect'].set(filedialog.askdirectory(parent=w) or fields['architect'].get())).pack(side='right')
        fields['remote']=tk.BooleanVar(value=cfg['remote']);ttk.Checkbutton(f,text='Telegram-бот (перезапуск; токен из переменной среды)',variable=fields['remote']).pack(anchor='w');fields['chat_id']=tk.StringVar(value=cfg['chat_id']);row=ttk.Frame(f);row.pack(fill='x');ttk.Label(row,text='Личный chat ID').pack(side='left');ttk.Entry(row,textvariable=fields['chat_id']).pack(side='right',fill='x',expand=True,padx=5)
        def save():
            try:svc.save(**{k:v.get().strip() if isinstance(v.get(),str) else v.get() for k,v in fields.items()});w.destroy()
            except ValueError as e:messagebox.showerror('MARK II',str(e),parent=w)
        ttk.Button(f,text='Сохранить',command=save).pack(anchor='e',pady=12)
    def hide(self):
        if self.tray is not None:self.root.withdraw();return
        try:
            import pystray
            from PIL import Image,ImageDraw
            im=Image.new('RGB',(64,64),BG);d=ImageDraw.Draw(im);d.ellipse((6,6,58,58),outline=CYAN,width=4);d.ellipse((22,22,42,42),outline=CYAN,width=3)
            self.tray=pystray.Icon('JarvisMarkII',im,'JARVIS MARK II',menu=pystray.Menu(pystray.MenuItem('Открыть',lambda *_:self.post(('show',None)),default=True),pystray.MenuItem('Выход',lambda *_:self.post(('exit',None)))))
            def run():
                try:self.tray.run(setup=lambda icon:(setattr(icon,'visible',True),self.post(('tray_ready',None))))
                except Exception:self.post(('show',None))
            threading.Thread(target=run,daemon=True).start();self.root.iconify()
        except Exception:self.root.iconify()
    def close(self):
        if self.tray is not None:
            threading.Thread(target=self.tray.stop,daemon=True).start()
