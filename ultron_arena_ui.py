"""ARENA workspace integrated into the existing ULTRON FORGE Dashboard."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import json,threading,queue,time,re,sqlite3
from pathlib import Path
from contextlib import closing
import arena_dota as dota
from ultron_clipboard import attach, attach_tree, paste_field
import arena_tools as local
import ultron_forge_ui as base
import ultron_ui as u
import ultron_forge as forge

DB=Path(__file__).resolve().parent/'ultron_arena.sqlite3'
TOOLS={t.id:t for t in (*dota.TOOLS,*local.TOOLS)}

def voice_route(t):
    s=t.casefold().strip()
    if s in ('открой аналитику дота','аналитика дота','аналитика доты','дота аналитика','открой арену','открой arena','центр дота','дота два аналитика','аналитика дота 2','дота 2 аналитика'):return ('arena_open','D01')
    if s in ('открой лабораторию альтрона','инструменты арены'):return ('arena_open','G01')
    m=re.fullmatch(r'открой инструмент\s+([dg])\s*(\d{1,2})',s)
    if m:
        k=m[1].upper()+f'{int(m[2]):02d}'
        if k in TOOLS:return ('arena_open',k)
    return None

def state_db():
    c=sqlite3.connect(DB,timeout=4)
    c.execute('CREATE TABLE IF NOT EXISTS favorites(id TEXT PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,tool TEXT NOT NULL,at TEXT NOT NULL,seconds REAL NOT NULL,state TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
    return c

def favorites():
    with closing(state_db()) as c:return {r[0] for r in c.execute('SELECT id FROM favorites')} & TOOLS.keys()
def toggle(k):
    with closing(state_db()) as c, c:
        if not c.execute('DELETE FROM favorites WHERE id=?',(k,)).rowcount:c.execute('INSERT INTO favorites VALUES(?)',(k,))
def pref(k,default=''):
    with closing(state_db()) as c:r=c.execute('SELECT value FROM prefs WHERE key=?',(k,)).fetchone();return r[0] if r else default
def set_pref(k,v):
    with closing(state_db()) as c,c:c.execute('INSERT INTO prefs VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,str(v)))
def record(k,sec,state):
    with closing(state_db()) as c,c:
        c.execute("INSERT INTO history(tool,at,seconds,state) VALUES(?,datetime('now','localtime'),?,?)",(k,round(sec,2),state));c.execute('DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT 200)')
def history():
    with closing(state_db()) as c:return c.execute('SELECT tool,at,seconds,state FROM history ORDER BY id DESC LIMIT 200').fetchall()

def read_json(path):
    with Path(path).open('rb') as f:b=f.read(16*1024*1024+1)
    if len(b)>16*1024*1024:raise ValueError('JSON превышает 16 МБ.')
    def reject(v):raise ValueError('Некорректное число JSON: '+v)
    value=json.loads(b.decode('utf-8-sig'),parse_constant=reject)
    if not isinstance(value,(dict,list)):raise ValueError('Нужен JSON-объект или массив OpenDota.')
    return value

# Human-readable display; keep raw JSON export available for reproducibility.
LABELS={'source':'Источник','action':'Действие','result':'Результат','localized_name':'Герой','hero_id':'ID героя','opponent_id':'ID противника','account_id':'ID игрока','player_slot':'Слот','kills':'Убийства','deaths':'Смерти','assists':'Помощь','kda':'KDA','gold_per_min':'GPM','xp_per_min':'XPM','last_hits':'Ластхиты','denies':'Денаи','net_worth':'Стоимость','winrate_pct':'Винрейт %','wins':'Победы','losses':'Поражения','games':'Матчи','matches':'Матчи','match_id':'ID матча','duration':'Длительность (с)','radiant_win':'Победа Radiant','radiant_score':'Счёт Radiant','dire_score':'Счёт Dire','won':'Победа','time':'Время (с)','start_time':'Unix-время начала','hardest':'Трудные матчапы','easiest':'Лёгкие матчапы','kill_participation_pct':'Участие в убийствах %','start_bar':'Начальный такт','section':'Секция','bars':'Такты','start_sec':'Начало (с)','end_sec':'Конец (с)' }
LABELS.update({'hero':'Герой','opponent':'Противник','hero_names_note':'Имена героев'})
def display_items(v):
    hidden=set()
    if 'hero' in v:hidden.add('hero_id')
    if 'opponent' in v:hidden.add('opponent_id')
    if 'hero' in v or 'localized_name' in v:hidden.add('id')
    return ((k,x) for k,x in v.items() if k not in hidden)
def scalar(v):
    if v is None:return '—'
    if isinstance(v,bool):return 'Да' if v else 'Нет'
    if isinstance(v,list) and all(not isinstance(x,(dict,list)) for x in v):return ', '.join(map(scalar,v))
    return str(v)
def report(v,depth=0):
    if depth>20:return ['  '*depth+'[глубина ограничена]']
    pad='  '*depth;out=[]
    if isinstance(v,dict):
        for k,x in display_items(v):
            name=LABELS.get(k,k)
            if isinstance(x,dict) or (isinstance(x,list) and any(isinstance(i,(dict,list)) for i in x)):
                out.append(pad+name+':');out.extend(report(x,depth+1))
            else:out.append(pad+name+': '+scalar(x))
    elif isinstance(v,list):
        if not v:out.append(pad+'Нет данных.')
        for i,x in enumerate(v,1):
            if isinstance(x,dict) and all(not isinstance(a,(dict,list)) for a in x.values()):out.append(pad+str(i)+'. '+' | '.join(LABELS.get(k,k)+': '+scalar(a) for k,a in display_items(x)))
            else:out.append(pad+str(i)+'.');out.extend(report(x,depth+1))
    else:out.append(pad+scalar(v))
    return out

class Dashboard(base.Dashboard):
    def __init__(self,j):
        self.arena_ai=False;self.arena_frame=None;self.arena_cancel=threading.Event();self.arena_queue=queue.Queue();self.arena_running=False;self.arena_result=None;self.arena_start=0;self.arena_tool=None;self.arena_vars={};self.arena_input_memory={};self.arena_file='';self.arena_domain='Dota 2';self.arena_message='Готово';self.arena_selected='';self.arena_refresh_after=None
        super().__init__(j)
        self.root.title('ULTRON 3.0 / ARENA • Dota 2 & FORGE');self.root.bind('<F4>',lambda e:self.navigate('ARENA'));self.root.after(120,self.arena_tick);self.feed.appendleft(('ARENA','30 Dota 2 + 30 локальных инструментов • F4'))
    def sidebar_ui(self):
        super().sidebar_ui()
        b=self.button(self.sidebar,'Dota 2 / ARENA',lambda:self.navigate('ARENA'),anchor='w',padx=10);b.configure(bg='#402729',fg=u.ACCENT,pady=4,font=(u.FONT,9,'bold'));b.pack(fill='x',padx=9,pady=2,before=self.nav['FORGE']);self.nav['ARENA']=b
    def navigate(self,page):
        if self.arena_frame is not None:self.arena_frame.grid_remove()
        if page!='ARENA':return super().navigate(page)
        self._forge_highlight=None
        if self.forge_frame is not None:self.forge_frame.grid_remove()
        if not self.shell.winfo_manager():self.legacy_view()
        for w in (self.home,self.detail,self.hub_panel,self.workspace,self.music_workspace):
            if w is not None:w.grid_remove()
        self.hub_visible_refresh=None;self.page='ARENA'
        if self.arena_frame is None:
            self.arena_frame=tk.Frame(self.body,bg=u.PANEL);self.build_arena(self.arena_frame)
        self.arena_frame.grid(row=0,column=0,sticky='nsew');self.highlight('ARENA');self.recolor(self.arena_frame)
    def open_nexus(self,tab=None):
        if self.arena_frame is not None:self.arena_frame.grid_remove()
        return super().open_nexus(tab)
    def request_arena(self,k=None):self.arena_queue.put(('open',k))
    def open_arena_tool(self,k):
        self.navigate('ARENA')
        if k in TOOLS:
            self.arena_domain_var.set('Dota 2' if k.startswith('D') else 'Локальные инструменты');self.arena_search.set('');self.arena_group.set('Все категории');self.arena_fav.set(False);self.refresh_arena();self.arena_tree.selection_set(k);self.arena_tree.see(k);self.select_arena()
    def build_arena(self,p):
        p.columnconfigure(0,weight=4,minsize=260);p.columnconfigure(1,weight=7,minsize=460);p.rowconfigure(2,weight=1)
        top=tk.Frame(p,bg=u.PANEL);top.grid(row=0,column=0,columnspan=2,sticky='ew',padx=12,pady=(10,4));self.arena_heading=self.label('ARENA / DOTA 2',22,u.TEXT,True,top);self.arena_heading.pack(side='left');self.label('30 Dota 2 + 30 локально  •  F4',10,u.MINT,True,top).pack(side='right')
        bar=tk.Frame(p,bg=u.PANEL);bar.grid(row=1,column=0,columnspan=2,sticky='ew',padx=12,pady=(2,6));self.arena_domain_var=tk.StringVar(value=self.arena_domain);ttk.Combobox(bar,textvariable=self.arena_domain_var,values=('Dota 2','Локальные инструменты'),state='readonly',width=22).pack(side='left',padx=(0,5));self.arena_search=tk.StringVar();e=ttk.Entry(bar,textvariable=self.arena_search);e.pack(side='left',fill='x',expand=True,padx=4);self.arena_group=tk.StringVar(value='Все категории');self.arena_group_box=ttk.Combobox(bar,textvariable=self.arena_group,state='readonly',width=17);self.arena_group_box.pack(side='left',padx=4);self.arena_fav=tk.BooleanVar(value=False);ttk.Checkbutton(bar,text='★',variable=self.arena_fav,command=self.refresh_arena).pack(side='left')
        left=tk.Frame(p,bg=u.CARD);left.grid(row=2,column=0,sticky='nsew',padx=(12,5),pady=(0,8));self.arena_count=self.label('—',9,u.DIM,False,left);self.arena_count.pack(anchor='w',padx=7,pady=4)
        wrap=tk.Frame(left,bg=u.CARD);wrap.pack(fill='both',expand=True);tree=ttk.Treeview(wrap,columns=('id','name'),show='headings',selectmode='browse');tree.heading('id',text='ID');tree.heading('name',text='Инструмент');tree.column('id',width=48,minwidth=48,stretch=False);tree.column('name',width=260,minwidth=185);sc=ttk.Scrollbar(wrap,command=tree.yview);sc.pack(side='right',fill='y');tree.configure(yscrollcommand=sc.set);tree.pack(fill='both',expand=True);self.arena_tree=tree;tree.bind('<<TreeviewSelect>>',lambda e:self.select_arena())
        foot=tk.Frame(left,bg=u.CARD);foot.pack(fill='x');self.button(foot,'★ Избранное',self.arena_favorite).pack(side='left',padx=5,pady=4);self.button(foot,'История',self.arena_history).pack(side='left',padx=4)
        right=tk.Frame(p,bg=u.PANEL);right.grid(row=2,column=1,sticky='nsew',padx=(5,12),pady=(0,8));self.arena_title=self.label('Выбери инструмент',16,u.ACCENT,True,right);self.arena_title.pack(anchor='w');self.arena_desc=self.label('',9,u.DIM,False,right,justify='left',wraplength=550,anchor='w');self.arena_desc.pack(fill='x',pady=(2,5));right.bind('<Configure>',lambda e:self.arena_desc.configure(wraplength=max(200,e.width-8)))
        self.arena_form=tk.Frame(right,bg=u.PANEL);self.arena_form.pack(fill='x');self.arena_form.columnconfigure(1,weight=1)
        sources=tk.Frame(right,bg=u.PANEL);sources.pack(fill='x',pady=(4,0));self.arena_source=self.label('Локальные расчёты',9,u.MINT,False,sources,anchor='w');self.arena_source.pack(side='left',fill='x',expand=True);self.arena_load=self.button(sources,'JSON…',self.arena_load_file);self.arena_load.pack(side='right',padx=2);self.arena_unload=self.button(sources,'Сброс JSON',self.arena_clear_file);self.arena_unload.pack(side='right',padx=2)
        buttons=tk.Frame(right,bg=u.PANEL);buttons.pack(fill='x',pady=4);self.arena_run_button=self.primary(buttons,'Выполнить',self.run_arena);self.arena_run_button.pack(side='left',padx=(0,3));self.arena_force=tk.BooleanVar(value=False);self.arena_refresh_toggle=ttk.Checkbutton(buttons,text='Обновить API',variable=self.arena_force);self.arena_refresh_toggle.pack(side='left',padx=4);self.button(buttons,'Стоп',lambda:self.arena_cancel.set()).pack(side='right',padx=3)
        self.arena_status=self.label('Готово',9,u.MINT,True,right,anchor='w');self.arena_status.pack(fill='x',pady=(0,3));out=tk.Frame(right,bg=u.CARD);out.pack(fill='both',expand=True);self.arena_output=tk.Text(out,bg='#0d1017',fg=u.TEXT,relief='flat',bd=0,wrap='word',font=(u.FONT,10),height=6,state='disabled');scroll=ttk.Scrollbar(out,command=self.arena_output.yview);scroll.pack(side='right',fill='y');self.arena_output.configure(yscrollcommand=scroll.set);self.arena_output.pack(fill='both',expand=True)
        bottom=tk.Frame(right,bg=u.PANEL);bottom.pack(fill='x',pady=(3,0));self.button(bottom,'Копировать',self.arena_copy).pack(side='left',padx=2);self.button(bottom,'Сохранить TXT',lambda:self.arena_export(False)).pack(side='left',padx=2);self.button(bottom,'Сохранить JSON',lambda:self.arena_export(True)).pack(side='left',padx=2);self.button(bottom,'ИИ-разбор',self.arena_analyze).pack(side='left',padx=2);self.button(bottom,'Запомнить Steam ID',self.arena_save_account).pack(side='right',padx=2)
        self.arena_domain_var.trace_add('write',self.arena_switch);self.arena_search.trace_add('write',self.arena_schedule);self.arena_group.trace_add('write',self.arena_schedule);self.arena_switch();e.focus_set()
    def arena_switch(self,*a):
        self.arena_domain=self.arena_domain_var.get();prefix='D' if self.arena_domain=='Dota 2' else 'G';self.arena_heading.configure(text='ARENA / DOTA 2' if prefix=='D' else 'ARENA / ЛОКАЛЬНЫЕ ИНСТРУМЕНТЫ');self.arena_group_box.configure(values=('Все категории',)+tuple(dict.fromkeys(t.group for t in TOOLS.values() if t.id.startswith(prefix))));self.arena_group.set('Все категории');self.refresh_arena()
    def arena_schedule(self,*a):
        if self.arena_refresh_after is not None:self.root.after_cancel(self.arena_refresh_after)
        self.arena_refresh_after=self.root.after(100,self.refresh_arena)
    def refresh_arena(self):
        if self.arena_refresh_after is not None:self.root.after_cancel(self.arena_refresh_after);self.arena_refresh_after=None
        prefix='D' if self.arena_domain_var.get()=='Dota 2' else 'G';q=self.arena_search.get().casefold().split();cat=self.arena_group.get();fav=favorites();ts=[t for t in TOOLS.values() if t.id.startswith(prefix) and (cat=='Все категории' or t.group==cat) and (not self.arena_fav.get() or t.id in fav) and all(x in (t.id+' '+t.title+' '+t.group+' '+t.description).casefold() for x in q)]
        self.sync_tree(self.arena_tree,[(t.id,(t.id,('★ ' if t.id in fav else '')+t.title)) for t in ts]);self.arena_count.configure(text=f'{len(ts)} / 30 • {self.arena_domain_var.get()}')
        if not ts:self.arena_title.configure(text='Нет совпадений');self.arena_tool=None;self.arena_selected='';return
        if not self.arena_tree.selection():self.arena_tree.selection_set(ts[0].id)
        self.select_arena()
    def arena_values(self):
        return {k:(v.get('1.0','end-1c') if isinstance(v,tk.Text) else v.get()) for k,v in self.arena_vars.items()}
    def select_arena(self):
        s=self.arena_tree.selection()
        if not s:return
        k=s[0]
        if self.arena_selected==k and self.arena_tool:return
        if self.arena_selected:self.arena_input_memory[self.arena_selected]=self.arena_values()
        self.arena_selected=k;t=self.arena_tool=TOOLS[k];self.arena_title.configure(text=t.id+'  '+t.title);self.arena_desc.configure(text=t.description);self.arena_file='';self.arena_vars={};self.arena_force.set(False)
        for w in self.arena_form.winfo_children():w.destroy()
        old=self.arena_input_memory.get(k,{})
        for i,(key,label,default) in enumerate(t.fields):
            self.label(label,9,u.DIM,False,self.arena_form,anchor='w').grid(row=i,column=0,sticky='nw',pady=2,padx=(0,8));value=old.get(key,pref('account_id',default) if key=='account_id' else default)
            if key in ('text','left','right'):
                w=tk.Text(self.arena_form,height=3,bg=u.CARD,fg=u.TEXT,insertbackground=u.TEXT,relief='flat',wrap='word');w.insert('1.0',value);w.grid(row=i,column=1,sticky='ew',pady=2);self.arena_vars[key]=w
            else:
                v=tk.StringVar(value=value);e=ttk.Entry(self.arena_form,textvariable=v);e.grid(row=i,column=1,sticky='ew',pady=2);self.arena_vars[key]=v;attach(e)
                if key=='account_id':
                    self.button(self.arena_form,'Вставить',lambda entry=e:self.arena_paste_account(entry)).grid(row=i,column=2,padx=3)
                if key in ('path','other'):
                    directory='папке' in label;self.button(self.arena_form,'…',lambda var=v,d=directory:self.arena_browse(var,d)).grid(row=i,column=2,padx=2)
        attach_tree(self.arena_form)
        if any(k in self.arena_vars for k in ('hero_id','other_id')):
            self.arena_desc.configure(text=t.description+' Примеры: SF, AM, Invoker, Пудж. Неоднозначные сокращения нужно уточнить.')
        self.arena_source.configure(text='OpenDota • отправляется только ID/параметр запроса' if t.source else 'Локально • без сетевого запроса');self.arena_load.configure(state='normal' if t.source else 'disabled');self.arena_unload.configure(state='normal' if t.source else 'disabled');self.arena_refresh_toggle.configure(state='normal' if t.source else 'disabled')
    def arena_paste_account(self,entry):
        try:paste_field(entry,replace_all=True)
        except tk.TclError as exc:messagebox.showerror('Буфер обмена',str(exc),parent=self.root)
    def arena_browse(self,var,directory):
        p=filedialog.askdirectory(parent=self.root) if directory else filedialog.askopenfilename(parent=self.root)
        if p:var.set(p)
    def arena_load_file(self):
        if not self.arena_tool or not self.arena_tool.source:return
        f=filedialog.askopenfilename(parent=self.root,filetypes=[('JSON','*.json'),('Все файлы','*.*')]);
        if f:self.arena_file=f;self.arena_source.configure(text='Локальный JSON: '+Path(f).name)
    def arena_clear_file(self):
        self.arena_file='';self.arena_source.configure(text='OpenDota • отправляется только ID/параметр запроса' if self.arena_tool and self.arena_tool.source else 'Локально')
    def arena_save_account(self):
        try:
            if 'account_id' not in self.arena_vars:raise ValueError('Выбери инструмент из категории «Игрок».')
            x=dota.account(self.arena_vars['account_id'].get());set_pref('account_id',x);self.arena_message='Steam ID сохранён локально.'
        except Exception as e:messagebox.showerror('ARENA',str(e),parent=self.root)
    def run_arena(self):
        if self.arena_running:return
        t=self.arena_tool
        if t is None:return
        values=self.arena_values()
        if any(len(v)>120000 for v in values.values()):messagebox.showerror('ARENA','Слишком много входных данных.',parent=self.root);return
        source_file=self.arena_file;refresh=self.arena_force.get();self.arena_cancel.clear();self.arena_running=True;self.arena_start=time.monotonic();self.arena_result=None;self.arena_run_button.configure(state='disabled');self.arena_set_output('Выполняется: '+t.title)
        def work():
            start=time.monotonic();state='ok';result=None
            try:
                if t.id.startswith('D'):
                    data=read_json(source_file) if source_file else None
                    if data is not None and t.source=='match' and not values.get('match_id') and isinstance(data,dict):values['match_id']=str(data.get('match_id',''))
                    result=dota.execute(t,values,data=data,cancel=self.arena_cancel,refresh=refresh)
                else:result=local.execute(t,values,self.arena_cancel)
                text='\n'.join(report(result))
                if len(text)>500000:raise ValueError('Результат слишком большой для интерфейса. Уменьши выборку.')
            except Exception as e:
                state='cancel' if self.arena_cancel.is_set() or isinstance(e,dota.Cancelled) else 'error';text='Остановлено.' if state=='cancel' else 'Ошибка: '+str(e);result=None
            secs=time.monotonic()-start
            try:record(t.id,secs,state)
            except Exception:pass
            self.arena_queue.put(('done',(t.id,state,result,text,secs)))
        threading.Thread(target=work,daemon=True,name='ARENA action').start()
    def arena_set_output(self,text):
        self.arena_output.configure(state='normal');self.arena_output.delete('1.0','end');self.arena_output.insert('1.0',text);self.arena_output.configure(state='disabled')
    def arena_tick(self):
        if self.j.closed.is_set():return
        try:
            for _ in range(30):
                try:k,v=self.arena_queue.get_nowait()
                except queue.Empty:break
                if k=='open':self.open_arena_tool(v)
                elif k=='done':
                    tid,state,result,text,secs=v;self.arena_running=False;self.arena_ai=False;self.arena_result=result;self.arena_message={'ok':'Готово','error':'Ошибка','cancel':'Отменено'}[state]+f' • {tid} • {secs:.2f} с';self.arena_set_output(text);self.arena_run_button.configure(state='normal')
            if self.arena_frame is not None:self.arena_status.configure(text=(f'Выполняется • {time.monotonic()-self.arena_start:.1f} с' if self.arena_running else self.arena_message))
        except tk.TclError:pass
        finally:
            if not self.j.closed.is_set():self.root.after(120,self.arena_tick)
    def arena_favorite(self):
        if self.arena_tool:toggle(self.arena_tool.id);self.refresh_arena()
    def arena_history(self):
        w=tk.Toplevel(self.root);w.title('ARENA / История');w.geometry('570x430');w.configure(bg=u.PANEL);t=tk.Text(w,bg='#0d1017',fg=u.TEXT,wrap='word',relief='flat');t.pack(fill='both',expand=True,padx=10,pady=10);t.insert('1.0','\n'.join(f'{at}  {k}  {state}  {sec:.2f} с' for k,at,sec,state in history()) or 'История пока пуста.');t.configure(state='disabled')
    def arena_copy(self):
        if self.arena_result is not None:self.root.clipboard_clear();self.root.clipboard_append('\n'.join(report(self.arena_result)))
    def arena_export(self,as_json):
        if self.arena_result is None:return
        p=filedialog.asksaveasfilename(parent=self.root,defaultextension='.json' if as_json else '.txt',filetypes=[('JSON','*.json')] if as_json else [('TXT','*.txt')]);
        if p:
            try:Path(p).write_text(json.dumps(self.arena_result,ensure_ascii=False,indent=2,allow_nan=False) if as_json else '\n'.join(report(self.arena_result)),encoding='utf-8');self.arena_message='Отчёт сохранён.'
            except Exception as e:messagebox.showerror('ARENA',str(e),parent=self.root)
    def palette(self):
        w=tk.Toplevel(self.root);w.title('ULTRON • Единый поиск');w.geometry('640x500');w.configure(bg=u.PANEL);w.transient(self.root)
        q=tk.StringVar();e=ttk.Entry(w,textvariable=q);e.pack(fill='x',padx=12,pady=12);box=tk.Listbox(w,bg='#0d1017',fg=u.TEXT,selectbackground='#402729',font=(u.FONT,11),relief='flat');box.pack(fill='both',expand=True,padx=12,pady=(0,8));entries=[]
        pages=[('ARENA','Dota 2 / ARENA'),('FORGE','Каталог FORGE')]+u.PAGES+[('CALENDAR','Календарь'),('KNOWLEDGE','База знаний'),('AI CORE','Модели'),('AGENTS','Агенты'),('WORKFLOWS','Старые сценарии')]
        def refresh(*a):
            text=q.get().casefold().strip();words=text.split();entries[:]=[(title,lambda k=k:self.navigate(k)) for k,title in pages if text in title.casefold()]
            if text:
                entries.extend((t.id+'  '+t.title,lambda k=t.id:self.open_arena_tool(k)) for t in TOOLS.values() if all(v in (t.id+' '+t.title+' '+t.group+' '+('Dota 2' if t.id.startswith('D') else '')).casefold() for v in words))
                entries.extend((t.id+'  '+t.title,lambda k=t.id:self.open_forge_tool(k)) for t in forge.filtered(text)[:100])
            box.delete(0,'end')
            for title,fn in entries:box.insert('end',title)
            if entries:box.selection_set(0)
        def run(event=None):
            if box.curselection():fn=entries[box.curselection()[0]][1];w.destroy();fn()
        q.trace_add('write',refresh);e.bind('<Return>',run);box.bind('<Double-1>',run);box.bind('<Return>',run);w.bind('<Escape>',lambda e:w.destroy());self.primary(w,'Открыть',run).pack(fill='x',padx=12,pady=(0,12));refresh();e.focus_set()
    def arena_analyze(self):
        if self.arena_running or self.arena_result is None:return
        if self.forge_running or self.mark4_running or (self.j.busy and not self.j.listening):messagebox.showinfo('ARENA','Сначала заверши другие AI-задачи.',parent=self.root);return
        old=self.arena_result;raw=json.dumps(old,ensure_ascii=False,allow_nan=False)
        if len(raw)>forge.MAX_AI_INPUT or forge.SECRET.search(raw):messagebox.showinfo('ARENA','Для ИИ-разбора нужен отчёт до 16 000 символов без возможных секретов.',parent=self.root);return
        if not messagebox.askyesno('ARENA','Передать этот отчёт локальной модели Ollama для анализа? Не отправляется в облако.',parent=self.root,default='no'):return
        instruction='Проанализируй только представленный отчёт. Если это Dota 2, дай конкретные рекомендации по тренировке после матча; не делай вывод о причинности из статистики. Если отчёт технический, объясни результат и предложи безопасные следующие шаги. Не выполняй команды и не выдумывай данные.'
        self.arena_cancel.clear();self.arena_running=True;self.arena_ai=True;self.arena_start=time.monotonic();self.arena_run_button.configure(state='disabled');self.arena_set_output('Локальный ИИ анализирует отчёт…')
        def work():
            start=time.monotonic();state='ok';result=None
            try:
                models=forge.models();model=next((x for x in models if x.startswith('qwen3:4b')),next((x for x in models if 'qwen' in x.casefold()),None))
                if not model:raise ValueError('Не найдена локальная модель Qwen в Ollama.')
                t=forge.Tool('ARENA','Разбор','ИИ-разбор','ai','Отчёт',instruction=instruction)
                answer=forge.generate(forge.payload(t,raw,model),self.arena_cancel)
                result={'source':'Локальная Ollama / '+model,'action':'ИИ-разбор отчёта','result':answer,'original_report':old};text='\n'.join(report(result))
                if len(text)>500000:raise ValueError('Слишком большой ответ.')
            except Exception as e:
                state='cancel' if self.arena_cancel.is_set() else 'error';text='Остановлено.' if state=='cancel' else 'Ошибка: '+str(e);result=None
            self.arena_queue.put(('done',('AI',state,result,text,time.monotonic()-start)))
        threading.Thread(target=work,daemon=True,name='ARENA review').start()
    def forge_run(self):
        if self.arena_ai:messagebox.showinfo('ARENA','Сначала заверши ИИ-разбор.',parent=self.root);return
        return super().forge_run()
    def run_job(self,fn,widget,ai=False):
        if ai and self.arena_ai:messagebox.showinfo('ARENA','Сначала заверши ИИ-разбор.',parent=self.root);return
        return super().run_job(fn,widget,ai)
    def stop_all(self):self.arena_cancel.set();return super().stop_all()
    def close(self):self.arena_cancel.set();return super().close()
