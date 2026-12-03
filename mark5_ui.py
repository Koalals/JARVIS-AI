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
from music_unified_ui import MusicUI

class Dashboard(MusicUI,nexus.Dashboard):
    def __init__(self,j):
        self.workspace=None;self.music_workspace=None;self.cmds=deque(maxlen=80);self.cmd_index=0;self.draft='';self.beat_selected=None;self.beat_playing=False
        super().__init__(j)
        self.root.title('J.A.R.V.I.S. // MARK V — ONE STUDIO')
        self.talk.configure(text='Джарвис готов к командам')
        for widget in self.header.winfo_children():
            if isinstance(widget,tk.Button) and 'NEXUS' in widget.cget('text'):widget.grid_remove()
        style=ttk.Style(self.root)
        style.configure('TEntry',fieldbackground='#0d2537',foreground=old.WHITE,insertcolor=old.CYAN)
        style.map('TEntry',fieldbackground=[('disabled','#142534'),('!disabled','#0d2537')],foreground=[('!disabled',old.WHITE)])
        # Both music shortcuts point to the same persistent page.
        self.root.bind('<F8>',lambda e:self.open_nexus('Beat Studio'))
        self.root.bind('<F7>',lambda e:self.open_nexus('Beat Studio'))
        self.root.bind('<Control-Shift-r>',lambda e:self.repeat_last())
        self.entry.bind('<Up>',lambda e:self.history_step(-1));self.entry.bind('<Down>',lambda e:self.history_step(1))
        self.focus=m.get_setting('focus_mode','0')=='1';self.focus_btn.configure(text='Тихий режим: '+('вкл' if self.focus else 'выкл'),fg=old.GREEN if self.focus else old.WHITE)
        self.feed.appendleft(('MARK V','Единая музыкальная студия • F7 / F8'))
        self.root.bind('<Escape>',lambda e:self.stop_all())
        for frame in self.shell.winfo_children():
            for w in frame.winfo_children():
                if isinstance(w,tk.Button) and w.cget('text')=='ОСТАНОВИТЬ':w.configure(text='Остановить',command=self.stop_all)
    def toggle_focus(self):
        super().toggle_focus();self.focus_btn.configure(text='Тихий режим: '+('вкл' if self.focus else 'выкл'));m.set_setting('focus_mode','1' if self.focus else '0')
    def refresh_status(self):
        super().refresh_status()
        self.talk.configure(text='ДЖАРВИС / '+self.j.state_text.get()[:65])
        self.system_label.configure(text='●  '+('НАГРЕВ' if self.warned else 'СИСТЕМА ВКЛЮЧЕНА'))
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
        if self.music_workspace is not None:self.music_workspace.grid_remove()
        super().navigate(page)
        names={'AI CORE':'Модели и настройки','AGENTS':'Агенты','TASKS':'Задачи','CALENDAR':'Календарь','MEMORY':'Память','CONVERSATIONS':'Диалог','KNOWLEDGE':'База знаний','TOOLS':'Протоколы','WORKFLOWS':'Сценарии'}
        if page in names and self.detail.winfo_children():
            for w in self.detail.winfo_children()[0].winfo_children():
                if isinstance(w,tk.Label) and w.cget('text')==page:w.configure(text=names[page])
    def open_nexus(self,tab=None):
        music=tab in ('Beat Studio','Neural Studio','Музыка')
        if not self.shell.winfo_manager():self.legacy_view()
        if self.workspace is None:
            self.mark4_window=self.root
            self.workspace=tk.Frame(self.body,bg=old.PANEL,highlightthickness=1,highlightbackground=old.EDGE)
            head=tk.Frame(self.workspace,bg='#102b40');head.pack(fill='x');self.label('Инструменты',16,old.CYAN,True,head).pack(side='left',padx=12,pady=8)
            self.nexus_status=tk.StringVar(value='LOCAL • Готов');tk.Label(head,textvariable=self.nexus_status,bg='#102b40',fg=old.GREEN,font=(old.FONT,9)).pack(side='right',padx=8)
            self.button(head,'← Центр',lambda:self.navigate('COMMAND CENTER')).pack(side='right',padx=6)
            bottom=tk.Frame(self.workspace,bg=old.PANEL);bottom.pack(side='bottom',fill='x',padx=8,pady=5);self.label('F8 — музыка • F9 — инструменты',9,old.MUTED,False,bottom).pack(side='left');self.button(bottom,'Остановить инструмент',lambda:self.mark4_cancel.set()).pack(side='right')
            style=ttk.Style(self.root);style.configure('Nexus.TNotebook',background=old.BG,borderwidth=0);style.configure('Nexus.TNotebook.Tab',background=old.CARD,foreground=old.MUTED,padding=(8,6));style.map('Nexus.TNotebook.Tab',background=[('selected','#16465d'),('active','#13374c')],foreground=[('selected',old.CYAN),('active',old.WHITE)])
            style.configure('Nexus.Treeview',background='#071726',fieldbackground='#071726',foreground=old.WHITE,rowheight=24,borderwidth=0);style.configure('Nexus.Treeview.Heading',background='#102b40',foreground=old.CYAN);style.map('Nexus.Treeview',background=[('selected','#16465d')],foreground=[('selected',old.WHITE)])
            self.nexus_book=ttk.Notebook(self.workspace,style='Nexus.TNotebook');self.nexus_book.pack(fill='both',expand=True,padx=7,pady=5);self.nexus_tabs={}
            for title,fn in [('Планировщик',self.scheduler_tab),('Файлы',self.files_tab),('AI Lab',self.ai_tab),('Команды',self.commands_tab),('Система',self.system_tab),('Developer',self.dev_tab),('Журнал',self.journal_tab)]:
                f=tk.Frame(self.nexus_book,bg=old.PANEL);self.nexus_book.add(f,text={'AI Lab':'Нейросети','Developer':'Разработка'}.get(title,title));self.nexus_tabs[title]=f;fn(f)
            self.refresh_alarms();self.nexus_book.bind('<<NotebookTabChanged>>',lambda e:self.highlight_nexus())
            self.music_workspace=tk.Frame(self.body,bg=old.PANEL,highlightthickness=1,highlightbackground=old.EDGE)
            self.beat_tab(self.music_workspace)
        self.home.grid_remove();self.detail.grid_remove()
        if music:
            self.workspace.grid_remove();self.music_workspace.grid(row=0,column=0,sticky='nsew');self.page='BEAT STUDIO';self.refresh_beats()
        else:
            self.music_workspace.grid_remove();self.workspace.grid(row=0,column=0,sticky='nsew');self.page='NEXUS'
        for b in self.nav.values():b.configure(bg=old.CARD,fg=old.WHITE)
        if tab in self.nexus_tabs:self.nexus_book.select(self.nexus_tabs[tab])
        self.highlight_nexus()
    def highlight_nexus(self):
        if self.page not in ('NEXUS','BEAT STUDIO'):return
        key=self.page
        for name,b in self.nav.items():b.configure(bg='#15465e' if name==key else old.CARD,fg=old.CYAN if name==key else old.WHITE)
    def nexus_exists(self):return self.workspace is not None and self.workspace.winfo_exists()
    def nexus_tick(self):
        super().nexus_tick()
        if self.nexus_exists() and not self.j.closed.is_set():
            try:
                self.ai_count.configure(text=f'{len(self.ai_input.get("1.0","end-1c")):,} / 24 000 символов')
                if time.monotonic()-getattr(self,'last_beat_refresh',0)>3 and self.page=='BEAT STUDIO':
                    self.last_beat_refresh=time.monotonic();self.refresh_beats()
            except tk.TclError:pass
    def scheduler_tab(self,p):
        try:
            bar=self.toolbar(p);self.alarm_label=self.label('Таймеры / уведомления',11,old.CYAN,True,bar);self.alarm_label.pack(side='left');self.watch_label=self.label('00:00:00',16,old.CYAN,True,bar);self.watch_label.pack(side='right')
            bar=self.toolbar(p)
            for title,fn in [('+ Таймер',self.new_alarm),('+ Повтор',self.new_repeat),('Pomodoro…',self.custom_focus),('▶ Секундомер',lambda:m.stopwatch('start')),('■ Стоп',lambda:m.stopwatch('stop')),('Сброс',lambda:m.stopwatch('reset'))]:self.button(bar,title,fn).pack(side='left',padx=2)
            self.alarms_tree=self.listbox(p,('Название','Срок / статус','Осталось','Повтор'),(230,150,90,100));bar=self.toolbar(p)
            for title,fn in [('Пауза',s.pause_timer),('Продолжить',s.resume_timer),('Отменить',s.cancel_timer)]:self.button(bar,title,lambda f=fn:self.selected(self.alarms_tree,f)).pack(side='left',padx=2)
            self.label('УВЕДОМЛЕНИЯ',9,old.MUTED,True,p).pack(anchor='w',padx=10);self.notices_tree=self.listbox(p,('Уведомление','Срок'),(360,150));bar=self.toolbar(p)
            self.button(bar,'Прочитано',lambda:self.selected(self.notices_tree,m.ack)).pack(side='left',padx=2)
            self.button(bar,'Прочитать все',lambda:self.action(s.ack_all)).pack(side='left',padx=2)
            self.button(bar,'Отложить…',self.snooze_notice).pack(side='left',padx=2)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.scheduler_tab', _ul2_error)
            raise
    def refresh_alarms(self):
        try:
            now=time.time();a=getattr(self,'alarm_rows',[])
            rows=[(r['id'],(r['title'],m.stamp(r['due']),s.remaining(r['due']-now),{0:'—',86400:'Ежедневно',604800:'Еженедельно'}.get(r['period'],'—'))) for r in a]
            rows.extend((r['id'],(r['title'],'На паузе',s.remaining(r['due']),'—')) for r in s.paused())
            # A poll may have captured the state just before pause; de-duplicate by id.
            self.sync_tree(self.alarms_tree,list(dict(rows).items()));self.sync_tree(self.notices_tree,[(n['id'],(n['title'],m.stamp(n['due']))) for n in getattr(self,'notice_rows',[])])
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.refresh_alarms', _ul2_error)
            raise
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
        try:
            super().files_tab(p);bar=self.toolbar(p)
            self.button(bar,'По расширению…',self.extension_search).pack(side='left',padx=2)
            self.button(bar,'Дубликаты',lambda:self.run_job(s.duplicates,self.file_output)).pack(side='left',padx=2)
            self.button(bar,'Инвентаризация',lambda:self.run_job(s.inventory,self.file_output)).pack(side='left',padx=2)
            self.button(bar,'SHA-256',self.hash_file).pack(side='left',padx=2)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.files_tab', _ul2_error)
            raise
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
        try:
            super().ai_tab(p);bar=self.toolbar(p);self.ai_count=self.label('0 / 24 000 символов',9,old.MUTED,False,bar);self.ai_count.pack(side='left')
            self.button(bar,'Экспорт ответа TXT',lambda:self.action(lambda:messagebox.showinfo('Экспорт',str(s.export_ai(self.ai_output.get('1.0','end-1c'))),parent=self.root))).pack(side='right')
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.ai_tab', _ul2_error)
            raise
    def commands_tab(self,p):
        # Preserve original saved commands and snippets; improve filtering and editing.
        try:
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
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.commands_tab', _ul2_error)
            raise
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
        try:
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
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.task_page', _ul2_error)
            raise
    def notes_page(self,p):
        try:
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
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.notes_page', _ul2_error)
            raise
    def system_tab(self,p):
        try:
            super().system_tab(p);bar=self.toolbar(p);self.button(bar,'CPU / аптайм',lambda:self.run_job(lambda e:s.system_extended(),self.sys_output)).pack(side='left',padx=2)
            def verify():
                p=filedialog.askopenfilename(parent=self.root,initialdir=m.EXPORT,filetypes=[('ZIP','*.zip')])
                if p:self.run_job(lambda e:s.verify_backup(p),self.sys_output)
            self.button(bar,'Проверить ZIP резервной копии',verify).pack(side='left',padx=2)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.system_tab', _ul2_error)
            raise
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
    def dev_tab(self,p):
        try:
            self.label('LOCAL DEVELOPER  /  текстовые инструменты без исполнения кода',10,old.CYAN,True,p).pack(anchor='w',padx=10,pady=6)
            self.label('Вход A / JSON / список команд (по одной на строку)',9,old.MUTED,False,p).pack(anchor='w',padx=10);self.dev_a=self.textarea(p,True,3)
            self.label('Вход B для сравнения',9,old.MUTED,False,p).pack(anchor='w',padx=10);self.dev_b=self.textarea(p,True,3);bar=self.toolbar(p)
            self.dev_out=self.textarea(p,False,4)
            def run(mode):
                a=self.dev_a.get('1.0','end-1c');b=self.dev_b.get('1.0','end-1c');self.run_job(lambda e:s.json_format(a) if mode=='json' else s.text_diff(a,b) if mode=='diff' else s.plan_preview(a),self.dev_out)
            for label,mode in [('JSON формат / проверка','json'),('Сравнить A и B','diff'),('План команд (без запуска)','plan')]:self.button(bar,label,lambda x=mode:run(x)).pack(side='left',padx=2)
            self.button(bar,'Копировать результат',lambda:self.copy(self.dev_out.get('1.0','end-1c'))).pack(side='left',padx=2)
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.dev_tab', _ul2_error)
            raise
    def journal_tab(self,p):
        try:
            self.label('ЖУРНАЛ ПРОЕКТА / локальные записи с датой',11,old.CYAN,True,p).pack(anchor='w',padx=10,pady=6);self.journal_input=self.textarea(p,True,4);bar=self.toolbar(p);self.journal_output=self.textarea(p,False,6)
            def refresh():self.output(self.journal_output,s.journal_list())
            def save():
                try:s.journal_add(self.journal_input.get('1.0','end-1c'));self.journal_input.delete('1.0','end');refresh()
                except ValueError as e:messagebox.showerror('Журнал',str(e),parent=self.root)
            self.button(bar,'Добавить запись',save).pack(side='left',padx=2);self.button(bar,'Обновить',refresh).pack(side='left',padx=2);refresh()
        except Exception as _ul2_error:
            from ultron_tools.failures import note as _ul2_note
            _ul2_note('mark5_ui.Dashboard.journal_tab', _ul2_error)
            raise
