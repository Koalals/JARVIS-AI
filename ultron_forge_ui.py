"""One-window FORGE overlay for ULTRON 1.0; preserves the existing music/voice engines."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading,queue,time,os
import ultron_ui as u
import ultron_forge as f
import ultron_hub as hub
import forge_hub
forge_hub.apply()

class Dashboard(u.Dashboard):
    def __init__(self,j):
        self.forge_frame=None;self.forge_cancel=threading.Event();self.forge_queue=queue.Queue();self.forge_running=False;self.forge_ai=False;self.forge_result='';self.forge_last_id='';self.forge_selected='';self.forge_started=0;self.forge_status_text='Готово';self.forge_pending=None;self.forge_refresh_id=None;self.forge_hidden=False;self.forge_diagnostic_running=False;self.forge_known_models=();self.forge_reduce_motion=False;self.vault_sequence=0
        super().__init__(j)
        self.forge_reduce_motion=f.pref('reduced_motion','0')=='1'
        self.root.title('ULTRON 2.0 / FORGE • Personal AI System')
        self.root.bind('<F5>',lambda e:self.navigate('FORGE'))
        self.root.after(150,self.forge_tick)
        self.feed.appendleft(('FORGE','500 действий • F5 • Ctrl+P'))
    def sidebar_ui(self):
        super().sidebar_ui()
        b=self.button(self.sidebar,'FORGE • 500 действий',lambda:self.navigate('FORGE'),anchor='w',padx=10);b.configure(bg='#402729',fg=u.ACCENT,pady=4,font=(u.FONT,9,'bold'));b.pack(fill='x',padx=9,pady=2,before=self.nav['CONVERSATIONS']);self.nav['FORGE']=b
    def navigate(self,page):
        self._forge_highlight=None
        if self.forge_frame is not None:self.forge_frame.grid_remove()
        if page!='FORGE':return super().navigate(page)
        if not self.shell.winfo_manager():self.legacy_view()
        for w in (self.home,self.detail,self.hub_panel,self.workspace,self.music_workspace):
            if w is not None:w.grid_remove()
        self.hub_visible_refresh=None;self.page='FORGE'
        if self.forge_frame is None:
            self.forge_frame=tk.Frame(self.body,bg=u.PANEL);self.build_forge(self.forge_frame)
        self.forge_frame.grid(row=0,column=0,sticky='nsew');self.highlight('FORGE');self.recolor(self.forge_frame)
    def open_nexus(self,tab=None):
        self._forge_highlight=None
        if self.forge_frame is not None:self.forge_frame.grid_remove()
        return super().open_nexus(tab)
    def palette(self):
        w=tk.Toplevel(self.root);w.title('ULTRON FORGE • Поиск');w.configure(bg=u.PANEL);w.geometry('640x500');w.transient(self.root)
        q=tk.StringVar();e=ttk.Entry(w,textvariable=q);e.pack(fill='x',padx=12,pady=12);box=tk.Listbox(w,bg='#0d1017',fg=u.TEXT,selectbackground='#402729',font=(u.FONT,11),relief='flat');box.pack(fill='both',expand=True,padx=12,pady=(0,8));rows=[]
        pages=[('FORGE','Каталог 500 действий')]+u.PAGES+[('CALENDAR','Календарь'),('KNOWLEDGE','База знаний'),('AI CORE','Модели'),('AGENTS','Агенты'),('WORKFLOWS','Старые сценарии')]
        def refresh(*a):
            key=q.get().casefold().strip();rows[:]=[(title,lambda k=k:self.navigate(k)) for k,title in pages if key in title.casefold()]
            if key:rows.extend((t.id+'  '+t.title,lambda id=t.id:self.open_forge_tool(id)) for t in f.filtered(key)[:100])
            box.delete(0,'end')
            for title,fn in rows:box.insert('end',title)
            if rows:box.selection_set(0)
        def run(event=None):
            if box.curselection():fn=rows[box.curselection()[0]][1];w.destroy();fn()
        q.trace_add('write',refresh);e.bind('<Return>',run);box.bind('<Double-1>',run);box.bind('<Return>',run);w.bind('<Escape>',lambda e:(w.destroy(),'break')[1]);self.primary(w,'Открыть',run).pack(fill='x',padx=12,pady=(0,12));refresh();e.focus_set()
    def open_forge_tool(self,id=None):
        self.navigate('FORGE')
        if id and id in f.REGISTRY:
            self.forge_query.set('');self.forge_category.set('Все категории');self.forge_kind.set('Все');self.forge_only_fav.set(False);self.refresh_forge();self.forge_tree.selection_set(id);self.forge_tree.see(id);self.select_forge()
    def request_forge(self,id=None):
        # Called from voice/command worker; Tk access only in forge_tick.
        self.forge_queue.put(('open',id))
    def build_forge(self,p):
        p.columnconfigure(0,weight=4,minsize=290);p.columnconfigure(1,weight=6,minsize=380);p.rowconfigure(2,weight=1)
        top=tk.Frame(p,bg=u.PANEL);top.grid(row=0,column=0,columnspan=2,sticky='ew',padx=13,pady=(10,4));self.label('FORGE  /  Каталог действий',21,u.TEXT,True,top).pack(side='left');self.label('500  •  100 локально + 400 AI',10,u.MINT,True,top).pack(side='right')
        bar=tk.Frame(p,bg=u.PANEL);bar.grid(row=1,column=0,columnspan=2,sticky='ew',padx=13,pady=(0,5));self.label('Поиск:',10,u.DIM,True,bar).pack(side='left');self.forge_query=tk.StringVar();q=ttk.Entry(bar,textvariable=self.forge_query);q.pack(side='left',fill='x',expand=True,padx=6)
        self.forge_category=tk.StringVar(value='Все категории');ttk.Combobox(bar,textvariable=self.forge_category,values=('Все категории',)+f.CATEGORIES,state='readonly',width=22).pack(side='left',padx=3)
        self.forge_kind=tk.StringVar(value='Все');ttk.Combobox(bar,textvariable=self.forge_kind,values=('Все','Без ИИ','AI'),state='readonly',width=8).pack(side='left',padx=3)
        self.forge_only_fav=tk.BooleanVar(value=False);ttk.Checkbutton(bar,text='★',variable=self.forge_only_fav,command=self.refresh_forge).pack(side='left',padx=4)
        left=tk.Frame(p,bg=u.CARD);left.grid(row=2,column=0,sticky='nsew',padx=(13,5),pady=4);self.forge_count=self.label('—',9,u.DIM,False,left);self.forge_count.pack(anchor='w',padx=7,pady=4)
        wrap=tk.Frame(left,bg=u.CARD);wrap.pack(fill='both',expand=True);tree=ttk.Treeview(wrap,columns=('id','name'),show='headings',selectmode='browse');tree.heading('id',text='ID');tree.heading('name',text='Действие');tree.column('id',width=55,minwidth=50,stretch=False);tree.column('name',width=270,minwidth=180);scroll=ttk.Scrollbar(wrap,command=tree.yview);scroll.pack(side='right',fill='y');tree.configure(yscrollcommand=scroll.set);tree.pack(fill='both',expand=True);self.forge_tree=tree;tree.bind('<<TreeviewSelect>>',lambda e:self.select_forge());tree.bind('<Return>',lambda e:self.forge_run());
        foot=tk.Frame(left,bg=u.CARD);foot.pack(fill='x',pady=4);self.button(foot,'★ Избранное',self.forge_favorite).pack(side='left',padx=4);self.button(foot,'История',self.forge_history).pack(side='left',padx=4)
        right=tk.Frame(p,bg=u.PANEL);right.grid(row=2,column=1,sticky='nsew',padx=(5,13),pady=4);self.forge_title=self.label('Выбери действие',15,u.ACCENT,True,right);self.forge_title.pack(anchor='w')
        self.forge_hint=self.label('',9,u.DIM,False,right,wraplength=470,justify='left',anchor='w');self.forge_hint.pack(fill='x',anchor='w',pady=(2,6));right.bind('<Configure>',lambda e:self.forge_hint.configure(wraplength=max(200,e.width-12)))
        self.forge_model=tk.StringVar(value=f.pref('model',''));modelrow=tk.Frame(right,bg=u.PANEL);modelrow.pack(fill='x');self.label('Модель:',9,u.DIM,True,modelrow).pack(side='left');self.forge_model_box=ttk.Combobox(modelrow,textvariable=self.forge_model,values=tuple(self.models),state='readonly',width=19);self.forge_model_box.pack(side='left',fill='x',expand=True,padx=4);self.button(modelrow,'Обновить',self.forge_models).pack(side='right');self.forge_model_box.bind('<<ComboboxSelected>>',lambda e:f.set_pref('model',self.forge_model.get()))
        self.label('ВХОДНЫЕ ДАННЫЕ',9,u.DIM,True,right).pack(anchor='w',pady=(6,0));self.forge_input=self.textarea(right,True,4)
        a=tk.Frame(right,bg=u.PANEL);a.pack(fill='x');self.primary(a,'Выполнить',self.forge_run).pack(side='left',padx=(0,3));self.button(a,'Пример',self.forge_example).pack(side='left',padx=2);self.button(a,'Файл',self.forge_file).pack(side='left',padx=2);self.button(a,'Стоп',lambda:self.forge_cancel.set()).pack(side='right',padx=2)
        self.forge_status=self.label('Готово',9,u.MINT,True,right);self.forge_status.pack(anchor='w',pady=(3,0));self.forge_output=self.textarea(right,False,4)
        bottom=tk.Frame(right,bg=u.PANEL);bottom.pack(fill='x');self.button(bottom,'Копировать',self.forge_copy).pack(side='left',padx=2);self.button(bottom,'Сохранить TXT',self.forge_export).pack(side='left',padx=2);self.button(bottom,'В заметку',self.forge_note).pack(side='left',padx=2);self.button(bottom,'В музыку',self.forge_music).pack(side='left',padx=2);self.button(bottom,'Диагностика',self.forge_diagnose).pack(side='right',padx=2)
        self.forge_motion_var=tk.BooleanVar(value=self.forge_reduce_motion);ttk.Checkbutton(top,text='Экономия анимации',variable=self.forge_motion_var,command=self.set_motion).pack(side='right',padx=10)
        for v in (self.forge_query,self.forge_category,self.forge_kind):v.trace_add('write',self.schedule_forge)
        self.refresh_forge();q.focus_set();self.update_models(self.models)
    def schedule_forge(self,*args):
        if self.forge_refresh_id is not None:self.root.after_cancel(self.forge_refresh_id)
        self.forge_refresh_id=self.root.after(130,self.refresh_forge)
    def refresh_forge(self):
        if self.forge_refresh_id is not None:
            self.root.after_cancel(self.forge_refresh_id);self.forge_refresh_id=None
        cat=self.forge_category.get();kind={'Без ИИ':'local','AI':'ai'}.get(self.forge_kind.get(),'');fav=f.favorites();tools=f.filtered(self.forge_query.get(),'' if cat=='Все категории' else cat,kind,fav if self.forge_only_fav.get() else None)
        self.sync_tree(self.forge_tree,[(t.id,(t.id,('★ ' if t.id in fav else '')+t.title)) for t in tools]);self.forge_count.configure(text=f'{len(tools)} / 500 • поиск по названию, теме и ID')
        if tools and not self.forge_tree.selection():self.forge_tree.selection_set(tools[0].id);self.select_forge()
        elif not tools:self.forge_selected='';self.forge_title.configure(text='Нет совпадений');self.forge_hint.configure(text='Измени поиск или фильтр.')
    def select_forge(self):
        sel=self.forge_tree.selection()
        if not sel:return
        t=f.REGISTRY[sel[0]];self.forge_selected=t.id;self.forge_title.configure(text=t.id+'  '+t.title);self.forge_hint.configure(text=('Без ИИ • ' if t.kind=='local' else 'Ollama • ')+t.hint)
    def forge_example(self):
        if not self.forge_selected:return
        t=f.REGISTRY[self.forge_selected]
        if t.kind=='ai':messagebox.showinfo('Пример','Для AI-действия введи свои сведения. Инструкция находится под названием.',parent=self.root);return
        self.forge_input.delete('1.0','end');self.forge_input.insert('1.0',t.example)
    def forge_file(self):
        path=filedialog.askopenfilename(parent=self.root,title='Выбери небольшой UTF-8 текстовый файл',filetypes=[('Текстовые файлы','*.txt *.md *.csv *.tsv *.json *.log *.py *.js *.sql'),('Все файлы','*.*')])
        if not path:return
        try:
            with open(path,'rb') as a:raw=a.read(f.MAX_INPUT*4+1)
            if len(raw)>f.MAX_INPUT*4:raise ValueError('Файл слишком большой.')
            text=raw.decode('utf-8-sig');
            if len(text)>f.MAX_INPUT or '\x00' in text:raise ValueError('Нужен небольшой текстовый файл.')
            self.forge_input.delete('1.0','end');self.forge_input.insert('1.0',text)
        except Exception as e:messagebox.showerror('FORGE',str(e),parent=self.root)
    def update_models(self,models):
        if self.forge_frame is None or not hasattr(self,'forge_model_box'):return
        vals=tuple(x for x in models if f.local_name(x));self.forge_model_box.configure(values=vals)
        if self.forge_model.get() not in vals:self.forge_model.set(next((x for x in vals if x.startswith('qwen3:4b')),vals[0] if vals else ''))
    def forge_models(self):
        def worker():
            try:self.forge_queue.put(('models',f.models()))
            except Exception as e:self.forge_queue.put(('message',str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def forge_run(self):
        if self.forge_running or self.forge_diagnostic_running or not self.forge_selected:return
        tool=f.REGISTRY[self.forge_selected];text=self.forge_input.get('1.0','end-1c');model=self.forge_model.get()
        try:
            f.validate(tool,text)
            if tool.kind=='ai' and not model:raise ValueError('Запусти Ollama и нажми «Обновить». Выбери модель.')
            if tool.kind=='ai' and (self.mark4_running or (self.j.busy and not self.j.listening)):raise ValueError('Сначала дождись завершения музыкальной или другой AI-задачи.')
        except Exception as e:messagebox.showinfo('FORGE',str(e),parent=self.root);return
        self.forge_cancel=threading.Event();ev=self.forge_cancel;self.forge_running=True;self.forge_ai=tool.kind=='ai';self.forge_started=time.monotonic();self.forge_result='';self.forge_last_id=tool.id;self.output(self.forge_output,'');self.forge_status_text='Выполняется'
        def work():
            state='ok';start=time.monotonic()
            try:result=f.execute(tool.id,text,model,ev,lambda part:self.forge_queue.put(('chunk',part)))
            except Exception as e:state='cancel' if ev.is_set() or isinstance(e,f.Cancelled) else 'error';result='Остановлено.' if state=='cancel' else 'Ошибка: '+str(e)
            elapsed=time.monotonic()-start
            try:f.record(tool.id,elapsed,state)
            except Exception:pass
            self.forge_queue.put(('finish',(result,state,elapsed)))
        threading.Thread(target=work,daemon=True,name='Forge action').start()
    def forge_tick(self):
        if self.j.closed.is_set():return
        try:
            for _ in range(120):
                try:k,v=self.forge_queue.get_nowait()
                except queue.Empty:break
                if k=='open':self.open_forge_tool(v)
                elif k=='models':self.update_models(v);self.forge_status_text=f'Моделей: {len(v)}'
                elif k=='message':self.forge_status_text=v
                elif k=='chunk':
                    if self.forge_frame is not None:
                        self.forge_output.configure(state='normal');self.forge_output.insert('end',v);self.forge_output.see('end');self.forge_output.configure(state='disabled')
                elif k=='finish':
                    result,state,elapsed=v;self.forge_running=False;self.forge_ai=False;self.forge_result=result if state=='ok' else '';self.output(self.forge_output,result);self.forge_status_text={'ok':'Готово','error':'Ошибка','cancel':'Отменено'}[state]+f' • {elapsed:.2f} с • {self.forge_last_id}'
                elif k=='diagnostic':self.forge_diagnostic_running=False;self.output(self.forge_output,v);self.forge_status_text='Диагностика завершена'
                elif k=='vault_result':
                    seq,tree,label,rows,error=v
                    if seq==self.vault_sequence and tree.winfo_exists():
                        if error:label.configure(text=error)
                        else:self.table_rows(tree,rows);label.configure(text=f'Найдено: {len(rows)}')
            if self.forge_frame is not None and tuple(self.models)!=self.forge_known_models:
                self.forge_known_models=tuple(self.models);self.update_models(self.models)
            if self.forge_frame is not None:self.forge_status.configure(text=(f'{self.forge_last_id} • {time.monotonic()-self.forge_started:.1f} с' if self.forge_running else ('Последний результат: ' if self.forge_result and self.forge_last_id!=self.forge_selected else '')+self.forge_status_text))
        except tk.TclError:pass
        finally:
            if not self.j.closed.is_set():self.root.after(150,self.forge_tick)
    def forge_favorite(self):
        if self.forge_selected:f.toggle_favorite(self.forge_selected);self.refresh_forge()
    def forge_copy(self):
        if self.forge_result:self.root.clipboard_clear();self.root.clipboard_append(self.forge_result)
    def forge_export(self):
        if not self.forge_result:return
        p=filedialog.asksaveasfilename(parent=self.root,defaultextension='.txt',initialfile=self.forge_last_id+'_result.txt',filetypes=[('Text','*.txt')]);
        if p:
            try:Path(p).write_text(self.forge_result,encoding='utf-8');self.forge_status_text='Результат сохранён'
            except Exception as e:messagebox.showerror('FORGE',str(e),parent=self.root)
    def forge_music(self):
        if self.forge_last_id!='A002' or not self.forge_result:
            messagebox.showinfo('Музыка','Сначала выполни действие A002 «Промпт ACE-Step».',parent=self.root);return
        text=self.forge_result.strip()
        if not 3<=len(text)<=750:
            messagebox.showinfo('Музыка','Промпт должен занимать 3–750 символов. Скопируй и сократи результат вручную.',parent=self.root);return
        if not messagebox.askyesno('Музыка','Подставить промпт в существующую студию ACE-Step? Генерация не запустится автоматически.',parent=self.root):return
        self.open_nexus('Beat Studio');self.music_prompt.delete('1.0','end');self.music_prompt.insert('1.0',text)
    def forge_note(self):
        if not self.forge_result:return
        if len(self.forge_result)>20000 or f.SECRET.search(self.forge_result):messagebox.showinfo('FORGE','Для заметки нужен результат до 20 000 символов без возможных секретов.',parent=self.root);return
        result=self.forge_result;title=f.REGISTRY.get(self.forge_last_id)
        self.edit_dialog('Результат → заметка',[('Название',title.title if title else 'FORGE',False),('Текст',result,True)],lambda a,b:u.data.add_note(hub.clean(a,160),hub.clean(b,20000)))
    def forge_history(self):
        w=tk.Toplevel(self.root);w.title('FORGE • История');w.geometry('700x420');w.configure(bg=u.PANEL);w.transient(self.root)
        self.label('Сохраняются только ID, время, длительность и статус. Текст не сохраняется.',10,u.DIM,False,w).pack(fill='x',padx=8,pady=8)
        t=self.gridtree(w,('Действие','Дата','Секунды','Статус'),(260,145,70,80))
        def refresh():self.table_rows(t,[(i,(id+' '+f.REGISTRY[id].title if id in f.REGISTRY else id,at,elapsed,state)) for i,(id,at,elapsed,state) in enumerate(f.history())])
        def clear():
            if messagebox.askyesno('FORGE','Очистить только историю FORGE?',parent=w):f.clear_history();refresh()
        self.button(w,'Очистить историю',clear).pack(anchor='e',padx=8,pady=5);refresh()
    def forge_diagnose(self):
        if self.forge_running or self.forge_diagnostic_running:return
        self.forge_diagnostic_running=True;self.forge_status_text='Проверяю компоненты…';self.forge_result=''
        def work():
            try:r=f.diagnostics()
            except Exception as e:r='Ошибка диагностики: '+str(e)
            self.forge_queue.put(('diagnostic',r))
        threading.Thread(target=work,daemon=True).start()
    def vault_page(self,p):
        self.label('Локальные текстовые документы • поиск по всей библиотеке • передача в FORGE только по твоему действию.',10,u.DIM,False,p,wraplength=800,justify='left').pack(anchor='w',padx=5)
        row=tk.Frame(p,bg=u.PANEL);row.pack(fill='x',padx=5,pady=5);q=tk.StringVar();entry=ttk.Entry(row,textvariable=q);entry.pack(side='left',fill='x',expand=True)
        status=self.label('Готово',9,u.MINT,False,p);status.pack(anchor='w',padx=5)
        tree=self.gridtree(p,('Документ','Источник / фрагмент'),(200,510),5);output=self.textarea(p,False,6)
        def refresh(searching=False):
            value=q.get().strip() if searching else '';self.vault_sequence+=1;seq=self.vault_sequence;status.configure(text='Поиск…' if value else 'Загрузка списка…')
            def work():
                try:
                    rows=[(x[1],(x[2],x[3].replace('\n',' '))) for x in hub.search(value)] if value else [(x['id'],(x['title'],x['source'])) for x in hub.documents()]
                    self.forge_queue.put(('vault_result',(seq,tree,status,rows,'')))
                except Exception as e:self.forge_queue.put(('vault_result',(seq,tree,status,[],str(e))))
            threading.Thread(target=work,daemon=True,name='Vault search').start()
        def read():
            if tree.selection():
                x=hub.document(self.select_id(tree));self.output(output,(x['body'][:24000]+'\n\n[Предпросмотр ограничен 24 000 символов]') if x and len(x['body'])>24000 else x['body'] if x else '')
        def imports():
            paths=filedialog.askopenfilenames(parent=self.root,title='Импорт текстовых файлов')
            if not paths or not messagebox.askyesno('Импорт','Скопировать текст выбранных файлов в локальную базу ULTRON?',parent=self.root,default='no'):return
            if len(paths)>100:messagebox.showinfo('Импорт','Выбери не более 100 файлов за раз.',parent=self.root);return
            def work(ev):
                results=[];count=0
                for path in paths:
                    if ev.is_set():break
                    count+=1
                    try:hub.doc_import(path)
                    except Exception as e:results.append(Path(path).name+': '+str(e))
                return f'Обработано: {count} / {len(paths)}. Ошибок: {len(results)}. Нажми «Обновить список».\n'+'\n'.join(results)
            self.hub_job(work,output)
        def ai(forge=False):
            if not tree.selection():return
            x=hub.document(self.select_id(tree))
            if not x:return
            limit=f.MAX_AI_INPUT if forge else 24000
            if len(x['body'])>limit and not messagebox.askyesno('Ограничение',f'В инструмент попадут первые {limit} символов. Продолжить?',parent=self.root):return
            if forge:
                self.navigate('FORGE');self.forge_input.delete('1.0','end');self.forge_input.insert('1.0',x['body'][:limit]);self.forge_query.set('резюме')
            else:
                self.open_nexus('AI Lab');self.ai_input.delete('1.0','end');self.ai_input.insert('1.0',x['body'][:limit])
        def remove():
            if tree.selection() and messagebox.askyesno('Удалить копию','Удалить только импортированный текст? Исходный файл останется.',parent=self.root,default='no'):
                hub.write('DELETE FROM docs WHERE id=?',(self.select_id(tree),));refresh();self.output(output,'')
        self.button(row,'Найти',lambda:refresh(True)).pack(side='left',padx=4);entry.bind('<Return>',lambda e:refresh(True));tree.bind('<<TreeviewSelect>>',lambda e:read());self.actions(p,[('+ Импорт',imports),('Обновить список',refresh),('В FORGE',lambda:ai(True)),('В AI Lab',ai),('Удалить копию',remove),('Старые заметки',lambda:self.navigate('KNOWLEDGE'))]);refresh()
    def health_page(self,p):
        super().health_page(p)
        self.label('FORGE: новые резервные копии также содержат избранное, настройки и метаданные запусков FORGE. Тексты запросов не входят.',9,u.DIM,False,p,wraplength=760,justify='left').pack(anchor='w',padx=5,pady=4)
        self.button(p,'Диагностика FORGE',lambda:(self.navigate('FORGE'),self.forge_diagnose())).pack(anchor='w',padx=5,pady=3)
    def run_job(self,fn,widget,ai=False):
        if ai and self.forge_ai:messagebox.showinfo('ULTRON','Сначала заверши AI-действие FORGE, чтобы не перегружать память.',parent=self.root);return
        return super().run_job(fn,widget,ai)
    def stop_all(self):self.forge_cancel.set();return super().stop_all()
    def close(self):self.forge_cancel.set();return super().close()
    def highlight(self,page):
        # Avoid repainting the sidebar every telemetry tick.
        if getattr(self,'_forge_highlight',None)==page and getattr(self,'_forge_nav_count',-1)==len(self.nav):return
        super().highlight(page);self._forge_highlight=page;self._forge_nav_count=len(self.nav)
    def set_motion(self):
        self.forge_reduce_motion=self.forge_motion_var.get();f.set_pref('reduced_motion','1' if self.forge_reduce_motion else '0')
    def animate_globe(self):
        # Existing timer stays intact; core can be switched to reduced motion with config.
        if getattr(self,'forge_reduce_motion',False) and self.tick%5:return
        return super().animate_globe()
