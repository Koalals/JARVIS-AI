"""MARK IV extends the MARK III UI without replacing its source or data."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
import threading, queue, time, os, sys
from pathlib import Path
from datetime import datetime
import mark4_services as m
import mark3_ui as old
import mark2_services as svc

class Dashboard(old.Dashboard):
    def __init__(self,j):
        self.mark4_window=None;self.mark4_cancel=threading.Event();self.mark4_jobs=queue.Queue();self.mark4_running=False;self.mark4_notice_ids=set();self.mark4_alarm_running=False;self.mark4_last_poll=0;self.mark4_last_update=0
        super().__init__(j)
        self.root.title('J.A.R.V.I.S. // MARK IV — NEXUS COMMAND CENTER')
        self.button(self.header,'NEXUS  •  F9',self.open_nexus).grid(row=0,column=4,padx=3)
        self.root.bind('<F9>',lambda e:self.open_nexus());self.root.bind('<Control-Shift-k>',lambda e:self.open_nexus('Команды'))
        self.feed.appendleft(('MARK IV','NEXUS • таймеры, файлы, локальный ИИ и диагностика'))
        self.root.after(500,self.nexus_tick)
    def close(self):
        self.mark4_cancel.set();super().close()
    def nexus_tick(self):
        if self.j.closed.is_set():return
        try:
            if not self.mark4_alarm_running and time.monotonic()-self.mark4_last_poll>=2:
                self.mark4_last_poll=time.monotonic();self.mark4_alarm_running=True
                def poll():
                    try:m.collect();self.mark4_jobs.put(('alarms',(m.alarms(),m.notices())))
                    except Exception as e:self.mark4_jobs.put(('alarm_error',type(e).__name__))
                threading.Thread(target=poll,daemon=True).start()
            while True:
                try:k,value=self.mark4_jobs.get_nowait()
                except queue.Empty:break
                if k=='alarms':
                    self.mark4_alarm_running=False
                    self.alarm_rows,self.notice_rows=value
                    for n in self.notice_rows:
                        if n['id'] not in self.mark4_notice_ids:
                            self.mark4_notice_ids.add(n['id'])
                            self.feed.appendleft(('NEXUS',n['title']))
                            if not self.focus:self.root.bell()
                    if self.nexus_exists():self.refresh_alarms()
                elif k=='alarm_error':
                    self.mark4_alarm_running=False
                    if not getattr(self,'alarm_error',False):self.feed.appendleft(('NEXUS','Планировщик: '+value));self.alarm_error=True
                elif k=='job':
                    self.mark4_running=False;result,widget=value
                    if self.nexus_exists() and widget.winfo_exists():self.output(widget,result)
                    self.feed.appendleft(('NEXUS','Инструмент завершён'))
                    if self.nexus_exists():self.nexus_status.set('Готово')
            if self.nexus_exists():
                s,r=m.stopwatch('read');self.watch_label.configure(text=f'{s//3600:02d}:{s//60%60:02d}:{s%60:02d}'+('  ▶' if r else ''))
                if hasattr(self,'alarm_label'):self.alarm_label.configure(text=f'Таймеры: {len(getattr(self,"alarm_rows",[]))}  •  Непрочитанные: {len(getattr(self,"notice_rows",[]))}')
        except tk.TclError:pass
        finally:
            if not self.j.closed.is_set():self.root.after(350,self.nexus_tick)
    def nexus_exists(self):return self.mark4_window is not None and self.mark4_window.winfo_exists()
    def open_nexus(self,tab=None):
        if self.nexus_exists():
            self.mark4_window.deiconify();self.mark4_window.lift()
            if tab in self.nexus_tabs:self.nexus_book.select(self.nexus_tabs[tab])
            return
        w=tk.Toplevel(self.root);self.mark4_window=w;w.title('JARVIS MARK IV // NEXUS');w.geometry(f'{min(1050,max(780,w.winfo_screenwidth()-100))}x{min(740,max(570,w.winfo_screenheight()-100))}');w.minsize(760,560);w.configure(bg=old.BG)
        w.protocol('WM_DELETE_WINDOW',lambda:(self.mark4_cancel.set(),w.destroy()));w.bind('<Escape>',lambda e:self.j.submit('хватит'))
        top=tk.Frame(w,bg=old.PANEL);top.pack(fill='x',padx=10,pady=8)
        self.label('◈  N E X U S  /  MARK IV',18,old.CYAN,True,top).pack(side='left',padx=10,pady=5)
        self.nexus_status=tk.StringVar(value='LOCAL • Готов');tk.Label(top,textvariable=self.nexus_status,bg=old.PANEL,fg=old.GREEN,font=(old.FONT,9)).pack(side='right',padx=10)
        bottom=tk.Frame(w,bg=old.PANEL);bottom.pack(side='bottom',fill='x',padx=10,pady=(0,10));self.label('Локальные данные • Без облака • F9 — открыть NEXUS',9,old.MUTED,False,bottom).pack(side='left',padx=8);self.button(bottom,'Остановить инструмент',lambda:self.mark4_cancel.set()).pack(side='right',padx=4)
        style=ttk.Style(w);style.configure('Nexus.TNotebook',background=old.BG,borderwidth=0);style.configure('Nexus.TNotebook.Tab',background=old.CARD,foreground=old.MUTED,padding=(14,8));style.map('Nexus.TNotebook.Tab',background=[('selected','#16465d'),('active','#13374c')],foreground=[('selected',old.CYAN),('active',old.WHITE)])
        style.configure('Nexus.Treeview',background='#071726',fieldbackground='#071726',foreground=old.WHITE,rowheight=26,borderwidth=0);style.configure('Nexus.Treeview.Heading',background='#102b40',foreground=old.CYAN,relief='flat');style.map('Nexus.Treeview',background=[('selected','#16465d')],foreground=[('selected',old.WHITE)])
        self.nexus_book=ttk.Notebook(w,style='Nexus.TNotebook');self.nexus_book.pack(fill='both',expand=True,padx=10,pady=(0,8));self.nexus_tabs={}
        for title,fn in [('Планировщик',self.scheduler_tab),('Файлы',self.files_tab),('AI Lab',self.ai_tab),('Команды',self.commands_tab),('Система',self.system_tab)]:
            f=tk.Frame(self.nexus_book,bg=old.PANEL);self.nexus_book.add(f,text=title);self.nexus_tabs[title]=f;fn(f)
        if tab in self.nexus_tabs:self.nexus_book.select(self.nexus_tabs[tab])
        self.refresh_alarms()
    def toolbar(self,p):
        bar=tk.Frame(p,bg=old.PANEL);bar.pack(fill='x',padx=10,pady=6);return bar
    def output(self,widget,value):
        widget.configure(state='normal');widget.delete('1.0','end');widget.insert('1.0',str(value));widget.configure(state='disabled')
    def textarea(self,p,editable=False,height=7):
        box=tk.Frame(p,bg=old.PANEL);box.pack(fill='both',expand=True,padx=10,pady=5);s=ttk.Scrollbar(box);s.pack(side='right',fill='y');t=tk.Text(box,height=height,bg='#071726',fg=old.WHITE,insertbackground=old.CYAN,font=(old.FONT,10),wrap='word',relief='flat',yscrollcommand=s.set);t.pack(side='left',fill='both',expand=True);s.configure(command=t.yview)
        if not editable:t.configure(state='disabled')
        return t
    def ask(self,title,prompt,default=''):
        return simpledialog.askstring(title,prompt,initialvalue=default,parent=self.mark4_window)
    def action(self,fn,refresh=None):
        try:
            result=fn()
            if refresh:refresh()
            return result
        except Exception as e:messagebox.showerror('NEXUS',str(e),parent=self.mark4_window)
    def run_job(self,fn,widget,ai=False):
        if self.mark4_running or (ai and self.j.busy and not self.j.listening):messagebox.showinfo('NEXUS','Дождись завершения текущего инструмента или останови его.',parent=self.mark4_window);return
        # A separate cancellation event; the original voice engine is untouched.
        self.mark4_cancel=threading.Event();event=self.mark4_cancel;self.mark4_running=True;self.nexus_status.set('Выполняю…');self.output(widget,'Выполняю локально…')
        def work():
            try:r=fn(event)
            except Exception as e:r='Отменено.' if event.is_set() else 'Ошибка: '+str(e)
            self.mark4_jobs.put(('job',(r,widget)))
        threading.Thread(target=work,daemon=True,name='Nexus tool').start()
    def scheduler_tab(self,p):
        bar=self.toolbar(p);self.alarm_label=self.label('Таймеры и уведомления',12,old.CYAN,True,bar);self.alarm_label.pack(side='left');self.watch_label=self.label('00:00:00',16,old.CYAN,True,bar);self.watch_label.pack(side='right')
        bar=self.toolbar(p)
        for title,fn in [('+ Таймер',self.new_alarm),('+ Повтор',self.new_repeat),('Фокус 25 мин',lambda:self.action(lambda:m.alarm('Фокус завершён',1500))),('Перерыв 5 мин',lambda:self.action(lambda:m.alarm('Перерыв завершён',300))),('Старт секундомера',lambda:m.stopwatch('start')),('Стоп',lambda:m.stopwatch('stop')),('Сброс',lambda:m.stopwatch('reset'))]:self.button(bar,title,fn).pack(side='left',padx=2)
        self.label('АКТИВНЫЕ ТАЙМЕРЫ',9,old.MUTED,True,p).pack(anchor='w',padx=10)
        self.alarms_tree=self.listbox(p,('Название','Срок','Повтор'),(260,145,100));self.button(p,'Отменить выбранный таймер',lambda:self.selected(self.alarms_tree,m.cancel_alarm)).pack(anchor='w',padx=10,pady=4)
        self.label('ЦЕНТР УВЕДОМЛЕНИЙ • сохраняются после перезапуска',9,old.MUTED,True,p).pack(anchor='w',padx=10)
        self.notices_tree=self.listbox(p,('Уведомление','Срок'),(380,170));bar=self.toolbar(p);self.button(bar,'Прочитано',lambda:self.selected(self.notices_tree,m.ack)).pack(side='left',padx=2);self.button(bar,'Отложить на 5 мин',lambda:self.selected(self.notices_tree,m.snooze)).pack(side='left',padx=2)
    def listbox(self,p,cols,widths):
        f=tk.Frame(p,bg=old.PANEL);f.pack(fill='both',expand=True,padx=10,pady=4);t=ttk.Treeview(f,columns=cols,show='headings',height=4,selectmode='browse',style='Nexus.Treeview');s=ttk.Scrollbar(f,command=t.yview);t.configure(yscrollcommand=s.set);s.pack(side='right',fill='y');t.pack(side='left',fill='both',expand=True)
        for c,width in zip(cols,widths):t.heading(c,text=c);t.column(c,width=width,minwidth=60)
        return t
    def sync_tree(self,t,rows):
        selected=t.selection();new={str(i):tuple(str(x) for x in v) for i,v in rows}
        current=t.get_children();
        if tuple(new)==current and all(tuple(str(x) for x in t.item(i,'values'))==v for i,v in new.items()):return
        if current:t.delete(*current)
        for i,v in new.items():t.insert('','end',iid=i,values=v)
        if selected and selected[0] in new:t.selection_set(selected[0])
    def refresh_alarms(self):
        self.sync_tree(self.alarms_tree,[(a['id'],(a['title'],m.stamp(a['due']),{0:'—',86400:'Ежедневно',604800:'Еженедельно'}[a['period']])) for a in getattr(self,'alarm_rows',[])])
        self.sync_tree(self.notices_tree,[(n['id'],(n['title'],m.stamp(n['due']))) for n in getattr(self,'notice_rows',[])])
    def selected(self,tree,fn):
        if tree.selection():self.action(lambda:fn(int(tree.selection()[0])))
    def new_alarm(self):
        title=self.ask('Таймер','Название','Таймер')
        if not title:return
        sec=simpledialog.askinteger('Таймер','Через сколько секунд?',minvalue=1,maxvalue=604800,parent=self.mark4_window,initialvalue=300)
        if sec:self.action(lambda:m.alarm(title,sec))
    def new_repeat(self):
        title=self.ask('Повтор','Название')
        if not title:return
        at=self.ask('Повтор','Местное время ЧЧ:ММ','09:00')
        if not at:return
        answer=messagebox.askyesnocancel('Повтор','Да — ежедневно. Нет — еженедельно (с ближайшего наступления указанного времени).',parent=self.mark4_window)
        if answer is not None:self.action(lambda:m.repeat(title,at,86400 if answer else 604800))
    def files_tab(self,p):
        bar=self.toolbar(p);self.folder_text=self.label(m.get_setting('folder','Папка не выбрана'),9,old.MUTED,False,bar,wraplength=650);self.folder_text.pack(side='left',fill='x',expand=True);self.button(bar,'Выбрать папку проекта',self.choose_folder).pack(side='right')
        self.label('Поиск ограничен выбранной папкой. Ссылки, скрытые и потенциально секретные файлы пропускаются.',9,old.MUTED,False,p,wraplength=690).pack(anchor='w',padx=10)
        bar=self.toolbar(p);q=ttk.Entry(bar);q.pack(side='left',fill='x',expand=True);self.file_output=self.textarea(p)
        # Read Tk values on main thread, never in the worker.
        def search(content):
            text=q.get();self.run_job(lambda e:m.file_search(text,content,e),self.file_output)
        for caption,mode in [('По имени',False),('По содержимому',True)]:self.button(bar,caption,lambda x=mode:search(x)).pack(side='left',padx=2)
        self.button(bar,'Задачи + заметки + фрагменты',lambda:self.search_data(q.get())).pack(side='left',padx=2)
        bar=self.toolbar(p);self.button(bar,'Статистика файла',lambda:self.load_file(False)).pack(side='left',padx=2);self.button(bar,'Открыть текст в AI Lab',lambda:self.load_file(True)).pack(side='left',padx=2)
    def choose_folder(self):
        p=filedialog.askdirectory(parent=self.mark4_window)
        if p:
            result=self.action(lambda:m.select_folder(p))
            if result:self.folder_text.configure(text=str(result))
    def search_data(self,q):self.run_job(lambda e:'\n'.join(m.search(q)) or 'Совпадений нет.',self.file_output)
    def load_file(self,into_ai):
        p=filedialog.askopenfilename(parent=self.mark4_window,filetypes=[('Текстовые файлы',' '.join('*'+x for x in sorted(m.TEXT_EXT))),('Все файлы','*.*')])
        if not p:return
        try:s=m.read_text(p)
        except Exception as e:messagebox.showerror('Файл',str(e),parent=self.mark4_window);return
        if into_ai:
            if len(s)>24000:messagebox.showerror('AI Lab','Текст превышает 24 000 символов. Выбери фрагмент вручную.',parent=self.mark4_window);return
            self.ai_input.delete('1.0','end');self.ai_input.insert('1.0',s);self.nexus_book.select(self.nexus_tabs['AI Lab'])
        else:self.output(self.file_output,m.text_stats(s))
    def ai_tab(self,p):
        row=self.toolbar(p);self.label('Модель Ollama:',9,old.MUTED,True,row).pack(side='left');self.ai_model=ttk.Combobox(row,values=self.models,state='readonly');self.ai_model.pack(side='left',fill='x',expand=True,padx=5)
        import jarvis_ai
        default=svc.config()['reason'] or jarvis_ai.MODEL
        self.ai_model.set(default if default in self.models else next(iter(self.models),''))
        def refresh():
            self.ai_model.configure(values=self.models)
            if self.ai_model.get() not in self.models:self.ai_model.set(next(iter(self.models),''))
        self.button(row,'Обновить список',refresh).pack(side='left');self.button(row,'Тест модели',self.test_model).pack(side='left',padx=3);self.button(row,'Сравнить',self.compare_models).pack(side='left',padx=3)
        self.label('Вставь текст или код. Обработка через 127.0.0.1:11434; ни одна команда из текста не выполняется.',9,old.MUTED,False,p,wraplength=750).pack(anchor='w',padx=10)
        self.label('ВХОДНЫЕ ДАННЫЕ',8,old.MUTED,True,p).pack(anchor='w',padx=10)
        self.ai_input=self.textarea(p,True,4);row=self.toolbar(p)
        for title,mode in [('Резюме','summary'),('Перевод','translate'),('Извлечь задачи','actions'),('Разбор кода','code'),('Редактура','rewrite'),('Вопрос по тексту','qa')]:self.button(row,title,lambda x=mode:self.ai_run(x)).pack(side='left',padx=2)
        self.label('РЕЗУЛЬТАТ  /  LOCAL INFERENCE',8,old.MUTED,True,p).pack(anchor='w',padx=10)
        self.ai_output=self.textarea(p,False,4);row=self.toolbar(p);self.button(row,'Копировать ответ',lambda:self.copy(self.ai_output.get('1.0','end').strip())).pack(side='left');self.button(row,'Вставить буфер обмена',self.paste_ai).pack(side='left',padx=3);self.button(row,'Очистить вход',lambda:self.ai_input.delete('1.0','end')).pack(side='left')
    def paste_ai(self):
        try:s=self.mark4_window.clipboard_get();m.clean(s,24000);self.ai_input.delete('1.0','end');self.ai_input.insert('1.0',s)
        except Exception as e:messagebox.showerror('Буфер обмена',str(e),parent=self.mark4_window)
    def copy(self,s):self.mark4_window.clipboard_clear();self.mark4_window.clipboard_append(s)
    def ai_run(self,mode):
        text=self.ai_input.get('1.0','end').strip();model=self.ai_model.get();question=self.ask('Вопрос','Что нужно выяснить?') if mode=='qa' else ''
        if mode=='qa' and not question:return
        try:m.clean(text,24000)
        except ValueError as e:messagebox.showerror('AI Lab',str(e),parent=self.mark4_window);return
        if not messagebox.askyesno('Локальный ИИ','Передать этот текст выбранной локальной модели Ollama? Ответ не будет выполнять действия.',parent=self.mark4_window,default='no'):return
        self.run_job(lambda e:m.local_ai(mode,text,model,e,question),self.ai_output,True)
    def test_model(self):
        model=self.ai_model.get();self.run_job(lambda e:m.model_test(model,e),self.ai_output,True)
    def compare_models(self):
        first=self.ai_model.get();others=[x for x in self.models if x!=first]
        if not first or not others:messagebox.showinfo('AI Lab','Для сравнения нужны две установленные модели.',parent=self.mark4_window);return
        choice=self.ask('Сравнение моделей','Вторая модель: '+', '.join(others)[:220],others[0])
        if choice not in others:return
        text=self.ai_input.get('1.0','end').strip() or 'Тестовый текст: JARVIS — локальная система управления компьютером. Она сохраняет задачи и работает с заметками.'
        if not messagebox.askyesno('Сравнение','Последовательно отправить этот текст обеим локальным моделям и сравнить резюме и время?',parent=self.mark4_window,default='no'):return
        def run(event):
            a=m.local_ai('summary',text,first,event)
            if event.is_set():return 'Отменено.'
            b=m.local_ai('summary',text,choice,event)
            return a+'\n\n'+'─'*35+'\n\n'+b
        self.run_job(run,self.ai_output,True)
    def commands_tab(self,p):
        self.label('ИЗБРАННЫЕ КОМАНДЫ • запускаются обычным маршрутизатором JARVIS',9,old.MUTED,True,p).pack(anchor='w',padx=10,pady=6)
        self.favorites_tree=self.listbox(p,('Команда',),(680,));bar=self.toolbar(p)
        def add():
            c=self.ask('Избранное','Команда JARVIS')
            if c:self.action(lambda:m.favorite(c),self.refresh_saved)
        def run():
            if self.favorites_tree.selection():
                c=self.favorites_tree.item(self.favorites_tree.selection()[0],'values')[0]
                self.mark4_window.withdraw();self.root.deiconify();self.root.lift();self.entry.delete(0,'end');self.entry.insert(0,c);self.entry.focus_set()
        self.button(bar,'+ Сохранить команду',add).pack(side='left',padx=2);self.button(bar,'Подставить в строку JARVIS',run).pack(side='left',padx=2);self.button(bar,'Удалить',lambda:self.remove_saved('favorites',self.favorites_tree)).pack(side='left',padx=2)
        self.label('ФРАГМЕНТЫ • шаблоны, промпты, текст и код',9,old.MUTED,True,p).pack(anchor='w',padx=10,pady=3)
        self.snippets_tree=self.listbox(p,('Название','Фрагмент'),(170,500));bar=self.toolbar(p)
        self.button(bar,'+ Сохранить фрагмент',self.new_snippet).pack(side='left',padx=2);self.button(bar,'Копировать',self.copy_snippet).pack(side='left',padx=2);self.button(bar,'Удалить',lambda:self.remove_saved('snippets',self.snippets_tree)).pack(side='left',padx=2)
        self.refresh_saved()
    def new_snippet(self):
        title=self.ask('Фрагмент','Название')
        if not title:return
        w=tk.Toplevel(self.mark4_window);w.title('Фрагмент');w.geometry('550x350');w.configure(bg=old.PANEL);t=self.textarea(w,True)
        def save():
            try:m.save_snippet(title,t.get('1.0','end'));w.destroy();self.refresh_saved()
            except Exception as e:messagebox.showerror('Фрагмент',str(e),parent=w)
        self.button(w,'Сохранить',save).pack(fill='x',padx=10,pady=8)
    def refresh_saved(self):
        self.sync_tree(self.favorites_tree,[(r['id'],(r['command'],)) for r in m.favorites()]);self.sync_tree(self.snippets_tree,[(r['id'],(r['title'],r['body'].replace('\n',' ')[:200])) for r in m.snippets()])
    def remove_saved(self,kind,tree):
        if tree.selection() and messagebox.askyesno('Удалить','Удалить выбранную запись?',parent=self.mark4_window,default='no'):self.action(lambda:m.remove(kind,int(tree.selection()[0])),self.refresh_saved)
    def copy_snippet(self):
        if self.snippets_tree.selection():
            i=int(self.snippets_tree.selection()[0]);s=next((x['body'] for x in m.snippets() if x['id']==i),'');self.copy(s)
    def system_tab(self,p):
        self.label('СИСТЕМА • отчёты без завершения процессов',10,old.CYAN,True,p).pack(anchor='w',padx=10,pady=6)
        row=self.toolbar(p);self.sys_output=self.textarea(p)
        for title,kind in [('Топ RAM','processes'),('Батарея','battery'),('Диск','disk'),('Сеть','network')]:self.button(row,title,lambda k=kind:self.run_job(lambda e:m.system_report(k),self.sys_output)).pack(side='left',padx=2)
        self.button(row,'Диагностика',lambda:self.run_job(lambda e:svc.diagnose()+'\nMARK IV: '+str(m.DB.exists()),self.sys_output)).pack(side='left',padx=2)
        row=self.toolbar(p)
        for title,fn in [('Экспорт CSV',m.export_csv),('Экспорт ICS',m.export_ics),('Резервная копия SQLite',m.backup)]:self.button(row,title,lambda f=fn:self.run_job(lambda e:'Создан файл:\n'+str(f()),self.sys_output)).pack(side='left',padx=2)
        self.button(row,'Папка экспорта',self.open_exports).pack(side='left',padx=2)
        self.label('CSV/ICS и архив могут содержать личные записи. Хранятся локально, без шифрования.',9,old.MUTED,False,p,wraplength=740).pack(anchor='w',padx=10,pady=4)
    def open_exports(self):
        m.EXPORT.mkdir(exist_ok=True)
        if os.name=='nt':os.startfile(str(m.EXPORT))
        else:self.output(self.sys_output,str(m.EXPORT))
