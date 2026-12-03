"""One-window MARK III + NEXUS. Builds upon existing UI and all original voice routes."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from pathlib import Path
from datetime import datetime,date,timedelta
from collections import deque
import time,os,json,threading
import mark3_ui as old
import mark3_data as d
import mark4_ui as nexus
import mark4_services as m
import mark5_services as s
import mark5_beats as beats
import mark5_neural as neural

class Dashboard(nexus.Dashboard):
    def __init__(self,j):
        self.workspace=None;self.cmds=deque(maxlen=80);self.cmd_index=0;self.draft='';self.beat_selected=None;self.beat_playing=False
        super().__init__(j)
        self.root.title('J.A.R.V.I.S. // MARK V — NEXUS INTEGRATED')
        style=ttk.Style(self.root)
        style.configure('TEntry',fieldbackground='#0d2537',foreground=old.WHITE,insertcolor=old.CYAN)
        style.map('TEntry',fieldbackground=[('disabled','#142534'),('!disabled','#0d2537')],foreground=[('!disabled',old.WHITE)])
        # Original MARK III sidebar and main dashboard remain intact.
        self.root.bind('<F8>',lambda e:self.open_nexus('Beat Studio'))
        self.root.bind('<F7>',lambda e:self.open_nexus('Neural Studio'))
        self.root.bind('<Control-Shift-r>',lambda e:self.repeat_last())
        self.entry.bind('<Up>',lambda e:self.history_step(-1));self.entry.bind('<Down>',lambda e:self.history_step(1))
        self.focus=m.get_setting('focus_mode','0')=='1';self.focus_btn.configure(text='FOCUS MODE • '+('ON' if self.focus else 'OFF'),fg=old.GREEN if self.focus else old.WHITE)
        self.feed.appendleft(('MARK V','NEXUS встроен • Beat Studio F8 • NEXUS F9'))
        self.root.bind('<Escape>',lambda e:self.stop_all())
        self.button(self.header,'BEAT • F8',lambda:self.open_nexus('Beat Studio')).grid(row=0,column=5,padx=3)
    def sidebar_ui(self):
        super().sidebar_ui()
        for name,caption,tab in [('NEXUS','◈   NEXUS','Планировщик'),('BEAT STUDIO','♫   Beat Studio','Beat Studio')]:
            b=self.button(self.sidebar,caption,lambda t=tab:self.open_nexus(t),anchor='w',padx=10);b.pack(fill='x',padx=7,pady=2);self.nav[name]=b
    def toggle_focus(self):
        super().toggle_focus();m.set_setting('focus_mode','1' if self.focus else '0')
    def stop_all(self):
        self.mark4_cancel.set();self.stop_preview();self.j.submit('хватит')
    def close(self):
        self.stop_preview();super().close()
    def record(self,name,text):
        from jarvis_ai import SECRET
        # Only user-entered messages, no secret history or automatic replay.
        if str(name).casefold() in ('ты','вы','user','пользователь','you') and not SECRET.search(str(text)):
            text=str(text).strip()
            if text and len(text)<=500 and (not self.cmds or self.cmds[-1]!=text):self.cmds.append(text);self.cmd_index=len(self.cmds)
        super().record(name,text)
    def send_entry(self,event=None):
        text=self.entry.get().strip()
        from jarvis_ai import SECRET
        if text and len(text)<=500 and not SECRET.search(text) and (not self.cmds or self.cmds[-1]!=text):self.cmds.append(text)
        self.cmd_index=len(self.cmds);super().send_entry(event)
    def history_step(self,delta):
        if not self.cmds:return 'break'
        if self.cmd_index==len(self.cmds):self.draft=self.entry.get()
        self.cmd_index=min(len(self.cmds),max(0,self.cmd_index+delta));text=self.draft if self.cmd_index==len(self.cmds) else list(self.cmds)[self.cmd_index]
        self.entry.delete(0,'end');self.entry.insert(0,text);return 'break'
    def repeat_last(self):
        if self.cmds:
            self.entry.delete(0,'end');self.entry.insert(0,self.cmds[-1]);self.entry.focus_set()
    def navigate(self,page):
        if page in ('NEXUS','BEAT STUDIO'):return self.open_nexus('Beat Studio' if page=='BEAT STUDIO' else None)
        if self.workspace is not None:self.workspace.grid_remove()
        super().navigate(page)
    def open_nexus(self,tab=None):
        if not self.shell.winfo_manager():self.legacy_view()
        if self.workspace is None:
            self.mark4_window=self.root
            self.workspace=tk.Frame(self.body,bg=old.PANEL,highlightthickness=1,highlightbackground=old.EDGE)
            head=tk.Frame(self.workspace,bg='#102b40');head.pack(fill='x');self.label('N E X U S  /  MARK V',16,old.CYAN,True,head).pack(side='left',padx=12,pady=8)
            self.nexus_status=tk.StringVar(value='LOCAL • Готов');tk.Label(head,textvariable=self.nexus_status,bg='#102b40',fg=old.GREEN,font=(old.FONT,9)).pack(side='right',padx=8)
            self.button(head,'← Центр',lambda:self.navigate('COMMAND CENTER')).pack(side='right',padx=6)
            bottom=tk.Frame(self.workspace,bg=old.PANEL);bottom.pack(side='bottom',fill='x',padx=8,pady=5);self.label('Локальные данные • F8 Beat Studio • F9 NEXUS',9,old.MUTED,False,bottom).pack(side='left');self.button(bottom,'Остановить инструмент',lambda:self.mark4_cancel.set()).pack(side='right')
            style=ttk.Style(self.root);style.configure('Nexus.TNotebook',background=old.BG,borderwidth=0);style.configure('Nexus.TNotebook.Tab',background=old.CARD,foreground=old.MUTED,padding=(8,6));style.map('Nexus.TNotebook.Tab',background=[('selected','#16465d'),('active','#13374c')],foreground=[('selected',old.CYAN),('active',old.WHITE)])
            style.configure('Nexus.Treeview',background='#071726',fieldbackground='#071726',foreground=old.WHITE,rowheight=24,borderwidth=0);style.configure('Nexus.Treeview.Heading',background='#102b40',foreground=old.CYAN);style.map('Nexus.Treeview',background=[('selected','#16465d')],foreground=[('selected',old.WHITE)])
            self.nexus_book=ttk.Notebook(self.workspace,style='Nexus.TNotebook');self.nexus_book.pack(fill='both',expand=True,padx=7,pady=5);self.nexus_tabs={}
            for title,fn in [('Планировщик',self.scheduler_tab),('Файлы',self.files_tab),('AI Lab',self.ai_tab),('Команды',self.commands_tab),('Система',self.system_tab),('Beat Studio',self.beat_tab),('Neural Studio',self.neural_tab),('Developer',self.dev_tab),('Журнал',self.journal_tab)]:
                f=tk.Frame(self.nexus_book,bg=old.PANEL);self.nexus_book.add(f,text=title);self.nexus_tabs[title]=f;fn(f)
            self.refresh_alarms();self.nexus_book.bind('<<NotebookTabChanged>>',lambda e:self.highlight_nexus())
        self.home.grid_remove();self.detail.grid_remove();self.workspace.grid(row=0,column=0,sticky='nsew');self.page='NEXUS'
        for b in self.nav.values():b.configure(bg=old.CARD,fg=old.WHITE)
        if tab in self.nexus_tabs:self.nexus_book.select(self.nexus_tabs[tab])
        self.highlight_nexus()
    def highlight_nexus(self):
        if self.page!='NEXUS':return
        key='BEAT STUDIO' if self.nexus_book.select()==str(self.nexus_tabs['Beat Studio']) else 'NEXUS'
        for name,b in self.nav.items():b.configure(bg='#15465e' if name==key else old.CARD,fg=old.CYAN if name==key else old.WHITE)
    def nexus_exists(self):return self.workspace is not None and self.workspace.winfo_exists()
    def nexus_tick(self):
        super().nexus_tick()
        if self.nexus_exists() and not self.j.closed.is_set():
            try:
                self.ai_count.configure(text=f'{len(self.ai_input.get("1.0","end-1c")):,} / 24 000 символов')
                if time.monotonic()-getattr(self,'last_beat_refresh',0)>3 and self.nexus_book.select()==str(self.nexus_tabs['Beat Studio']):
                    self.last_beat_refresh=time.monotonic();self.refresh_beats()
            except tk.TclError:pass
    def scheduler_tab(self,p):
        bar=self.toolbar(p);self.alarm_label=self.label('Таймеры / уведомления',11,old.CYAN,True,bar);self.alarm_label.pack(side='left');self.watch_label=self.label('00:00:00',16,old.CYAN,True,bar);self.watch_label.pack(side='right')
        bar=self.toolbar(p)
        for title,fn in [('+ Таймер',self.new_alarm),('+ Повтор',self.new_repeat),('Pomodoro…',self.custom_focus),('▶ Секундомер',lambda:m.stopwatch('start')),('■ Стоп',lambda:m.stopwatch('stop')),('Сброс',lambda:m.stopwatch('reset'))]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.alarms_tree=self.listbox(p,('Название','Срок / статус','Осталось','Повтор'),(230,150,90,100));bar=self.toolbar(p)
        for title,fn in [('Пауза',s.pause_timer),('Продолжить',s.resume_timer),('Отменить',s.cancel_timer)]:self.button(bar,title,lambda f=fn:self.selected(self.alarms_tree,f)).pack(side='left',padx=2)
        self.label('УВЕДОМЛЕНИЯ',9,old.MUTED,True,p).pack(anchor='w',padx=10);self.notices_tree=self.listbox(p,('Уведомление','Срок'),(360,150));bar=self.toolbar(p)
        self.button(bar,'Прочитано',lambda:self.selected(self.notices_tree,m.ack)).pack(side='left',padx=2)
        self.button(bar,'Прочитать все',lambda:self.action(s.ack_all)).pack(side='left',padx=2)
        self.button(bar,'Отложить…',self.snooze_notice).pack(side='left',padx=2)
    def refresh_alarms(self):
        now=time.time();a=getattr(self,'alarm_rows',[])
        rows=[(r['id'],(r['title'],m.stamp(r['due']),s.remaining(r['due']-now),{0:'—',86400:'Ежедневно',604800:'Еженедельно'}.get(r['period'],'—'))) for r in a]
        rows.extend((r['id'],(r['title'],'На паузе',s.remaining(r['due']),'—')) for r in s.paused())
        # A poll may have captured the state just before pause; de-duplicate by id.
        self.sync_tree(self.alarms_tree,list(dict(rows).items()));self.sync_tree(self.notices_tree,[(n['id'],(n['title'],m.stamp(n['due']))) for n in getattr(self,'notice_rows',[])])
    def custom_focus(self):
        n=simpledialog.askinteger('Pomodoro','Минуты работы',initialvalue=25,minvalue=1,maxvalue=180,parent=self.root)
        if not n:return
        rest=simpledialog.askinteger('Pomodoro','Минуты отдыха (после работы)',initialvalue=5,minvalue=1,maxvalue=60,parent=self.root)
        if rest:self.action(lambda:(m.alarm('Фокус завершён — начни перерыв',n*60),m.alarm('Перерыв завершён',(n+rest)*60)))
    def snooze_notice(self):
        if not self.notices_tree.selection():return
        n=simpledialog.askinteger('Отложить','На сколько минут?',initialvalue=5,minvalue=1,maxvalue=1440,parent=self.root)
        if n:self.selected(self.notices_tree,lambda i:m.snooze(i,n*60))
    def files_tab(self,p):
        super().files_tab(p);bar=self.toolbar(p)
        self.button(bar,'По расширению…',self.extension_search).pack(side='left',padx=2)
        self.button(bar,'Дубликаты',lambda:self.run_job(s.duplicates,self.file_output)).pack(side='left',padx=2)
        self.button(bar,'Инвентаризация',lambda:self.run_job(s.inventory,self.file_output)).pack(side='left',padx=2)
        self.button(bar,'SHA-256',self.hash_file).pack(side='left',padx=2)
    def extension_search(self):
        ext=self.ask('Расширение','Расширение файла, например dwg','dwg')
        if ext:self.run_job(lambda e:s.file_filter(ext,cancel=e),self.file_output)
    def hash_file(self):
        try:base=m.scope()
        except ValueError as e:messagebox.showerror('SHA-256',str(e),parent=self.root);return
        p=filedialog.askopenfilename(parent=self.root,initialdir=base)
        if p:
            expected=self.ask('SHA-256','Ожидаемый хеш (можно оставить пустым)','')
            if expected is None:return
            def run(e):
                h=s.digest_file(p,e);return h+ ('\nСовпадает.' if h==expected.strip().lower() else '\nНЕ совпадает.' ) if expected.strip() else h
            self.run_job(run,self.file_output)
    def ai_tab(self,p):
        super().ai_tab(p);bar=self.toolbar(p);self.ai_count=self.label('0 / 24 000 символов',9,old.MUTED,False,bar);self.ai_count.pack(side='left')
        self.button(bar,'Экспорт ответа TXT',lambda:self.action(lambda:messagebox.showinfo('Экспорт',str(s.export_ai(self.ai_output.get('1.0','end-1c'))),parent=self.root))).pack(side='right')
    def commands_tab(self,p):
        # Preserve original saved commands and snippets; improve filtering and editing.
        bar=self.toolbar(p);self.fav_filter=tk.StringVar();self.label('Избранное / поиск:',9,old.MUTED,True,bar).pack(side='left');ttk.Entry(bar,textvariable=self.fav_filter).pack(side='left',fill='x',expand=True,padx=5)
        self.favorites_tree=self.listbox(p,('Команда',),(680,));bar=self.toolbar(p)
        def add():
            c=self.ask('Избранное','Команда JARVIS')
            if c:self.action(lambda:m.favorite(c),self.refresh_saved)
        def fill(event=None):
            if self.favorites_tree.selection():
                cmd=self.favorites_tree.item(self.favorites_tree.selection()[0],'values')[0];self.entry.delete(0,'end');self.entry.insert(0,cmd);self.entry.focus_set()
        self.favorites_tree.bind('<Double-1>',fill)
        for title,fn in [('+ Избранное',add),('В строку команды',fill),('Удалить',lambda:self.remove_saved('favorites',self.favorites_tree)),('Последняя команда',self.repeat_last)]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.label('ФРАГМЕНТЫ',9,old.MUTED,True,p).pack(anchor='w',padx=10);self.snippets_tree=self.listbox(p,('Название','Фрагмент'),(180,500));bar=self.toolbar(p)
        for title,fn in [('+ Новый',self.new_snippet),('Редактировать',self.edit_saved),('Копировать',self.copy_snippet),('Удалить',lambda:self.remove_saved('snippets',self.snippets_tree))]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.fav_filter.trace_add('write',lambda *a:self.refresh_saved());self.refresh_saved()
    def refresh_saved(self):
        q=self.fav_filter.get().casefold();self.sync_tree(self.favorites_tree,[(r['id'],(r['command'],)) for r in m.favorites() if q in r['command'].casefold()]);self.sync_tree(self.snippets_tree,[(r['id'],(r['title'],r['body'].replace('\n',' ')[:200])) for r in m.snippets()])
    def edit_saved(self):
        if not self.snippets_tree.selection():return
        i=int(self.snippets_tree.selection()[0]);item=next((x for x in m.snippets() if x['id']==i),None)
        if item:self.edit_text_dialog('Фрагмент',item['title'],item['body'],lambda a,b:s.edit_snippet(i,a,b),self.refresh_saved)
    def edit_text_dialog(self,caption,title,body,save,refresh):
        w=tk.Toplevel(self.root);w.title(caption);w.geometry('560x380');w.configure(bg=old.PANEL);w.transient(self.root);e=ttk.Entry(w);e.insert(0,title);e.pack(fill='x',padx=10,pady=7);t=self.textarea(w,True);t.insert('1.0',body)
        def done():
            try:save(e.get(),t.get('1.0','end-1c'))
            except Exception as exc:messagebox.showerror(caption,str(exc),parent=w);return
            w.destroy();refresh()
        self.button(w,'Сохранить',done).pack(fill='x',padx=10,pady=6)
    def task_page(self,p,calendar=False):
        bar=self.toolbar(p);self.button(bar,'+ Задача',self.new_task).pack(side='left');day=tk.StringVar(value=date.today().isoformat());q=tk.StringVar();status=tk.StringVar(value='Все')
        if calendar:ttk.Entry(bar,textvariable=day,width=12).pack(side='left',padx=3)
        ttk.Entry(bar,textvariable=q,width=19).pack(side='left',fill='x',expand=True,padx=5);ttk.Combobox(bar,textvariable=status,values=['Все','Открытые','Готовые','Просроченные'],state='readonly',width=15).pack(side='left')
        tree=self.tree(p,('Срок','Задача','Статус'),(145,350,100));rows={}
        def refresh(*a):
            nonlocal rows
            try:data=d.tasks(date.fromisoformat(day.get()).isoformat() if calendar else None)
            except ValueError:return
            now=datetime.now().isoformat(timespec='minutes');rows={str(t['id']):t for t in data if q.get().casefold() in t['title'].casefold() and (status.get()=='Все' or status.get()=='Открытые' and not t['done'] or status.get()=='Готовые' and t['done'] or status.get()=='Просроченные' and not t['done'] and t['due']<=now)}
            self.sync_tree(tree,[(i,(t['due'].replace('T',' '),t['title'],'Готово' if t['done'] else 'Открыта')) for i,t in rows.items()])
        def edit():
            if not tree.selection():return
            t=rows[tree.selection()[0]];title=self.ask('Задача','Название',t['title'])
            if title is None:return
            due=self.ask('Задача','Дата и время ГГГГ-ММ-ДД ЧЧ:ММ',t['due'].replace('T',' '))
            if due:self.action(lambda:s.edit_task(t['id'],title,due),refresh)
        def action(op):
            if not tree.selection():return
            i=int(tree.selection()[0])
            if op=='delete':
                if not messagebox.askyesno('Удалить','Удалить задачу?',parent=self.root,default='no'):return
                d.delete_task(i)
            else:d.task_done(i,op=='done')
            refresh()
        bottom=self.toolbar(p)
        for title,fn in [('Редактировать',edit),('Готово',lambda:action('done')),('Вернуть',lambda:action('open')),('Удалить',lambda:action('delete')),('Обновить',refresh)]:self.button(bottom,title,fn).pack(side='left',padx=2)
        if calendar:
            for label,delta in [('← день',-1),('день →',1)]:
                def shift(n=delta):
                    try:day.set((date.fromisoformat(day.get())+timedelta(days=n)).isoformat());refresh()
                    except ValueError:pass
                self.button(bottom,label,shift).pack(side='right',padx=2)
        q.trace_add('write',refresh);status.trace_add('write',refresh);day.trace_add('write',refresh);tree.bind('<Double-1>',lambda e:edit());refresh()
    def notes_page(self,p):
        super().notes_page(p)
        # Original tree is nested within a frame; locate robustly.
        def find(w):
            if isinstance(w,ttk.Treeview):return w
            for child in w.winfo_children():
                res=find(child)
                if res is not None:return res
        tree=find(p)
        def edit():
            if tree is None or not tree.selection():return
            i=int(tree.selection()[0]);item=next((n for n in d.notes() if n['id']==i),None)
            if item:self.edit_text_dialog('Заметка',item['title'],item['body'],lambda a,b:s.edit_note(i,a,b),lambda:self.navigate('KNOWLEDGE'))
        self.button(p,'Редактировать',edit).pack(side='left',padx=3)
    def system_tab(self,p):
        super().system_tab(p);bar=self.toolbar(p);self.button(bar,'CPU / аптайм',lambda:self.run_job(lambda e:s.system_extended(),self.sys_output)).pack(side='left',padx=2)
        def verify():
            p=filedialog.askopenfilename(parent=self.root,initialdir=m.EXPORT,filetypes=[('ZIP','*.zip')])
            if p:self.run_job(lambda e:s.verify_backup(p),self.sys_output)
        self.button(bar,'Проверить ZIP резервной копии',verify).pack(side='left',padx=2)
    def beat_tab(self,p):
        self.label('BEAT STUDIO 2.0  /  SOUND ENGINE  •  FL STUDIO',13,old.CYAN,True,p).pack(anchor='w',padx=10,pady=5)
        row=self.toolbar(p);fields={}
        for name,val,choices,width in [('Жанр','trap',list(beats.GENRES),12),('BPM','140',None,5),('Тональность','A',list(beats.KEYS),5),('Такты','8',['4','8','16'],4),('Swing %','12',None,5),('Seed (пусто=новый)','',None,12)]:
            box=tk.Frame(row,bg=old.PANEL);box.pack(side='left',padx=4);self.label(name,8,old.MUTED,False,box).pack(anchor='w');v=tk.StringVar(value=val);fields[name]=v
            w=ttk.Combobox(box,textvariable=v,values=choices,state='readonly',width=width) if choices else tk.Entry(box,textvariable=v,width=width,bg='#0d2537',fg=old.WHITE,insertbackground=old.CYAN,relief='flat',highlightbackground=old.EDGE,highlightthickness=1);w.pack()
            if name=='Жанр':w.bind('<<ComboboxSelected>>',lambda e:fields['BPM'].set(str(beats.GENRES[fields['Жанр'].get()])))
        row2=self.toolbar(p)
        for name,val,choices,width in [('Настроение','auto',list(beats.sound.MOODS),12),('Банк звуков','auto',list(beats.sound.KITS),10),('Движок','2',['2','1'],4),('Тип импорта','auto',['auto','kick','snare','hihat'],9)]:
            box=tk.Frame(row2,bg=old.PANEL);box.pack(side='left',padx=4);self.label(name,8,old.MUTED,False,box).pack(anchor='w');v=tk.StringVar(value=val);fields[name]=v;ttk.Combobox(box,textvariable=v,values=choices,state='readonly',width=width).pack()
        def import_kit():
            folder=filedialog.askdirectory(parent=self.root,title='Выбери папку WAV Drum Kit')
            if folder:
                category=fields['Тип импорта'].get();self.run_job(lambda e:beats.sound.import_kit(folder,e,category),self.beat_output)
        def show_bank():
            counts=beats.sound.counts();self.output(self.beat_output,'Библиотека (встроенные / свои):\n'+' • '.join(f"{part}: {v['builtin']}/{v['user']}" for part,v in counts.items())+'\nБанк: '+str(beats.sound.BANK)+'\nСвои WAV: '+str(beats.sound.USER_BANK))
        self.button(row2,'+ Drum Kit…',import_kit).pack(side='left',padx=3)
        self.button(row2,'Звуки / количество',show_bank).pack(side='left',padx=3)
        self.beat_fields=fields;bar=self.toolbar(p)
        def generate(variation=False):
            try:
                cfg=beats.recipe(fields['Жанр'].get(),fields['BPM'].get(),fields['Тональность'].get(),fields['Такты'].get(),None if variation else fields['Seed (пусто=новый)'].get(),fields['Swing %'].get(),engine=fields['Движок'].get(),kit=fields['Банк звуков'].get(),mood=fields['Настроение'].get())
                if variation:fields['Seed (пусто=новый)'].set('')
            except ValueError as e:messagebox.showerror('Beat Studio',str(e),parent=self.root);return
            auto=m.get_setting('neural_open','0')=='1'
            def job(e):
                folder=beats.generate(cfg,e)
                return 'Бит готов: '+str(folder)+'\n'+neural.export_report(folder,cfg['bpm'],e,auto)
            self.run_job(job,self.beat_output)
        self.button(bar,'▶ Создать бит',generate).pack(side='left',padx=2);self.button(bar,'Новая вариация',lambda:generate(True)).pack(side='left',padx=2);self.button(bar,'Открыть FL Studio',lambda:self.action(lambda:messagebox.showinfo('FL Studio',beats.launch_fl(),parent=self.root))).pack(side='left',padx=2);self.button(bar,'Путь FL64.exe',self.configure_fl).pack(side='left',padx=2);self.button(bar,'Скрипты FL…',self.install_fl_scripts).pack(side='left',padx=2)
        self.beat_tree=self.listbox(p,('Бит','BPM','Такты','Key'),(290,60,55,60));self.beat_tree.bind('<<TreeviewSelect>>',lambda e:self.draw_pattern());self.pattern=tk.Canvas(p,height=112,bg='#071726',highlightthickness=1,highlightbackground=old.EDGE);self.pattern.pack(fill='x',padx=10,pady=4);self.pattern.bind('<Configure>',lambda e:self.draw_pattern());self.beat_output=self.textarea(p,False,3);self.output(self.beat_output,'Seed пустой = каждый раз новая композиция. 108 встроенных WAV; импорт своих ударных через Drum Kit. auto — смешанный банк; builtin — встроенный; user — свои ударные при наличии. Движок 1 — старый синтез. В папке нового бита есть исходные samples/ и sounds.json.')
        bar=self.toolbar(p)
        for title,fn in [('Обновить',self.refresh_beats),('Слушать WAV',self.preview_beat),('Стоп WAV',self.stop_preview),('Папка MIDI/WAV',self.open_beat),('Загрузить рецепт',self.load_recipe),('FLP / открыть',self.flp_selected)]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.refresh_beats()
    def draw_pattern(self):
        c=self.pattern;c.delete('all');p=self.selected_beat()
        if not p:
            c.create_text(12,14,anchor='w',text='Выбери бит • визуализация первых четырёх тактов',fill=old.MUTED,font=(old.FONT,9));return
        try:cfg=beats.load_recipe(p/'recipe.json');ev=beats.saved_events(p,cfg)
        except (ValueError,OSError,TypeError):return
        w=max(100,c.winfo_width());h=max(90,c.winfo_height());left=77;unit=(w-left-10)/64;row=(h-14)/6
        for i in range(65):
            x=left+i*unit;c.create_line(x,5,x,h-5,fill='#285669' if i%16==0 else '#163044')
        for i,part in enumerate(beats.PARTS):
            y=7+i*row;c.create_text(7,y+row/2,anchor='w',text=part.upper(),fill=old.MUTED,font=(old.FONT,8));c.create_line(left,y+row,w-8,y+row,fill='#18364a')
            for at,n,dur,v in ev[part]:
                if at>=7680:continue
                x=left+at/120*unit;x2=min(w-10,x+max(2,dur/120*unit));c.create_rectangle(x,y+3,x2,y+row-3,fill=['#17c4ee','#36dfb8','#4b8cdb','#a8a2ff','#27869a','#f0b968'][i],outline='')
    def install_fl_scripts(self):
        p=self.selected_beat()
        if not p:messagebox.showinfo('FL Studio','Сначала выбери бит в библиотеке.',parent=self.root);return
        default=Path.home()/'Documents'/'Image-Line'/'FL Studio'/'Settings'/'Piano roll scripts'
        folder=filedialog.askdirectory(parent=self.root,title='Выбери пользовательскую папку Piano roll scripts',initialdir=str(default if default.exists() else Path.home()))
        if folder and messagebox.askyesno('FL Studio','Установить шесть скриптов нот для выбранного бита? Они не будут запущены автоматически.',parent=self.root,default='no'):
            self.action(lambda:messagebox.showinfo('FL Studio','Скрипты сохранены:\n'+str(beats.install_fl_scripts(p,folder))+'\nОткрой пустой Piano Roll и выбери скрипт нужной дорожки.',parent=self.root))
    def configure_fl(self):
        p=filedialog.askopenfilename(parent=self.root,filetypes=[('FL Studio EXE','FL64.exe FL.exe'),('EXE','*.exe')])
        if p and Path(p).name.lower() in ('fl64.exe','fl.exe'):m.set_setting('fl_exe',p)
        elif p:messagebox.showerror('FL Studio','Выбери именно FL64.exe или FL.exe.',parent=self.root)
    def refresh_beats(self):
        rows=[];self.beat_paths={}
        for p in beats.library():
            try:
                cfg=beats.load_recipe(p/'recipe.json')
                self.beat_paths[p.name]=p;rows.append((p.name,(p.name,cfg['bpm'],cfg['bars'],cfg['key'])))
            except (OSError,ValueError,TypeError):continue
        self.sync_tree(self.beat_tree,rows)
    def selected_beat(self):
        if not self.beat_tree.selection():return None
        return self.beat_paths.get(self.beat_tree.selection()[0])
    def preview_beat(self):
        p=self.selected_beat()
        if not p:return
        if os.name=='nt':
            import winsound
            try:winsound.PlaySound(str(p/'mix.wav'),winsound.SND_FILENAME|winsound.SND_ASYNC);self.beat_playing=True
            except RuntimeError as e:messagebox.showerror('WAV',str(e),parent=self.root)
        else:self.output(self.beat_output,'WAV: '+str(p/'mix.wav')+'\nВстроенное прослушивание доступно в Windows.')
    def stop_preview(self):
        if self.beat_playing and os.name=='nt':
            import winsound
            try:winsound.PlaySound(None,0)
            except RuntimeError:pass
        self.beat_playing=False
    def open_beat(self):
        p=self.selected_beat()
        if not p:return
        if os.name=='nt':os.startfile(str(p))
        else:self.output(self.beat_output,str(p))
    def load_recipe(self):
        p=self.selected_beat()
        if p:
            cfg=beats.load_recipe(p/'recipe.json')
            for name,key in [('Жанр','genre'),('BPM','bpm'),('Тональность','key'),('Такты','bars'),('Swing %','swing'),('Seed (пусто=новый)','seed'),('Настроение','mood'),('Банк звуков','kit'),('Движок','engine')]:self.beat_fields[name].set(str(cfg[key]))
    def flp_selected(self):
        folder=self.selected_beat()
        if not folder:return
        cfg=beats.load_recipe(folder/'recipe.json')
        open_after=messagebox.askyesno('FLP','Открыть новый проект в FL Studio после экспорта? Сначала сохрани текущий проект.',parent=self.root,default='no')
        self.run_job(lambda e:neural.export_report(folder,cfg['bpm'],e,open_after),self.beat_output)
    def neural_tab(self,p):
        self.label('NEURAL BEAT STUDIO  /  ACE-STEP • MIDI-GPT • FLP',13,old.CYAN,True,p).pack(anchor='w',padx=10,pady=5)
        self.label('Описание музыки для ACE-Step (лучше на английском)',9,old.MUTED,False,p).pack(anchor='w',padx=10)
        self.neural_prompt=self.textarea(p,True,3);self.neural_prompt.insert('1.0','Dark UK drill instrumental, eerie bells, sliding 808, syncopated drums, varied arrangement')
        row=self.toolbar(p);self.neural_bpm=tk.StringVar(value='180');self.neural_seconds=tk.StringVar(value='60')
        for title,var in [('BPM',self.neural_bpm),('Секунд',self.neural_seconds)]:
            self.label(title,9,old.MUTED,False,row).pack(side='left',padx=3);ttk.Entry(row,textvariable=var,width=7).pack(side='left',padx=3)
        split=tk.BooleanVar(value=m.get_setting('neural_split','1')=='1');auto=tk.BooleanVar(value=m.get_setting('neural_open','0')=='1')
        ttk.Checkbutton(row,text='Demucs',variable=split,command=lambda:m.set_setting('neural_split','1' if split.get() else '0')).pack(side='left',padx=4)
        ttk.Checkbutton(row,text='Открыть FLP автоматически',variable=auto,command=lambda:m.set_setting('neural_open','1' if auto.get() else '0')).pack(side='left',padx=4)
        row=self.toolbar(p)
        def ace():
            prompt=self.neural_prompt.get('1.0','end-1c');bpm=self.neural_bpm.get();seconds=self.neural_seconds.get();sp=split.get();op=auto.get()
            self.run_job(lambda e:neural.neural_track(prompt,bpm,seconds,sp,op,e),self.neural_output)
        def midi():
            f=self.beat_fields
            try:cfg=beats.recipe(f['Жанр'].get(),f['BPM'].get(),f['Тональность'].get(),f['Такты'].get(),None,f['Swing %'].get(),engine=2,kit=f['Банк звуков'].get(),mood=f['Настроение'].get())
            except ValueError as ex:messagebox.showerror('MIDI-GPT',str(ex),parent=self.root);return
            op=auto.get()
            def job(e):
                folder=neural.midi_melody(cfg,e);return 'MIDI-GPT + Sound Engine: '+str(folder)+'\n'+neural.export_report(folder,cfg['bpm'],e,op)+'\n'+neural.export_report(folder,cfg['bpm'],e,False,'midi')
            self.run_job(job,self.neural_output)
        self.button(row,'▶ ACE-Step: трек',ace).pack(side='left',padx=2)
        self.button(row,'MIDI-GPT: мелодия',midi).pack(side='left',padx=2)
        self.button(row,'Статус моделей',lambda:self.run_job(lambda e:neural.status(),self.neural_output)).pack(side='left',padx=2)
        self.label('MIDI-GPT использует жанр, BPM, тональность и такты из Beat Studio; заменяет мелодию.',9,old.MUTED,False,p).pack(anchor='w',padx=10)
        row=self.toolbar(p)
        def export_folder(mode='audio'):
            path=filedialog.askdirectory(parent=self.root,title='Выбери папку бита JARVIS')
            if not path:return
            folder=Path(path);meta=folder/'recipe.json' if (folder/'recipe.json').exists() else folder/'neural.json'
            try:bpm=int(json.loads(meta.read_text(encoding='utf-8'))['bpm'])
            except (OSError,ValueError,KeyError):
                bpm=simpledialog.askinteger('FLP','Темп BPM?',initialvalue=140,minvalue=30,maxvalue=300,parent=self.root)
                if bpm is None:return
            op=auto.get();self.run_job(lambda e:neural.export_report(folder,bpm,e,op,mode),self.neural_output)
        self.button(row,'Собрать FLP из папки',export_folder).pack(side='left',padx=2)
        self.button(row,'FLP с нотами MIDI',lambda:export_folder('midi')).pack(side='left',padx=2)
        def open_library():
            neural.LIBRARY.mkdir(parents=True,exist_ok=True)
            if os.name=='nt':os.startfile(str(neural.LIBRARY))
            else:self.output(self.neural_output,str(neural.LIBRARY))
        self.button(row,'Нейротреки',open_library).pack(side='left',padx=2)
        self.neural_output=self.textarea(p,False,9)
        self.output(self.neural_output,'Сначала INSTALL_MODELS.cmd; затем START_ACE.cmd. ACE-Step создает аудио; Demucs разделяет его. FLP создается внешним DawVert, без имитации кликов. MIDI-GPT заменяет мелодию существующего Sound Engine. F7 — эта вкладка. Проверяй открытие и звук проекта в FL Studio.')
    def dev_tab(self,p):
        self.label('LOCAL DEVELOPER  /  текстовые инструменты без исполнения кода',10,old.CYAN,True,p).pack(anchor='w',padx=10,pady=6)
        self.label('Вход A / JSON / список команд (по одной на строку)',9,old.MUTED,False,p).pack(anchor='w',padx=10);self.dev_a=self.textarea(p,True,3)
        self.label('Вход B для сравнения',9,old.MUTED,False,p).pack(anchor='w',padx=10);self.dev_b=self.textarea(p,True,3);bar=self.toolbar(p)
        self.dev_out=self.textarea(p,False,4)
        def run(mode):
            a=self.dev_a.get('1.0','end-1c');b=self.dev_b.get('1.0','end-1c');self.run_job(lambda e:s.json_format(a) if mode=='json' else s.text_diff(a,b) if mode=='diff' else s.plan_preview(a),self.dev_out)
        for label,mode in [('JSON формат / проверка','json'),('Сравнить A и B','diff'),('План команд (без запуска)','plan')]:self.button(bar,label,lambda x=mode:run(x)).pack(side='left',padx=2)
        self.button(bar,'Копировать результат',lambda:self.copy(self.dev_out.get('1.0','end-1c'))).pack(side='left',padx=2)
    def journal_tab(self,p):
        self.label('ЖУРНАЛ ПРОЕКТА / локальные записи с датой',11,old.CYAN,True,p).pack(anchor='w',padx=10,pady=6);self.journal_input=self.textarea(p,True,4);bar=self.toolbar(p);self.journal_output=self.textarea(p,False,6)
        def refresh():self.output(self.journal_output,s.journal_list())
        def save():
            try:s.journal_add(self.journal_input.get('1.0','end-1c'));self.journal_input.delete('1.0','end');refresh()
            except ValueError as e:messagebox.showerror('Журнал',str(e),parent=self.root)
        self.button(bar,'Добавить запись',save).pack(side='left',padx=2);self.button(bar,'Обновить',refresh).pack(side='left',padx=2);refresh()
