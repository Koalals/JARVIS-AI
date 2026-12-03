"""Temporary opt-in sampling of named legacy calls, without retaining inputs or outputs."""
from collections import defaultdict
from pathlib import Path
import inspect,json,sys,threading,time

TARGETS=json.loads(Path(__file__).with_name('legacy.json').read_text(encoding='utf-8'))

class Recorder:
    def __init__(self):
        self.active=False
        self.latest={}
        self.previous={}
        self.lock=threading.Lock()
        self.owner=None

    def start(self):
        if self.active:return
        if sys.getprofile() is not None or threading.getprofile() is not None:
            raise ValueError('Уже включён другой профилировщик Python.')
        self.previous=self.latest
        self.latest={}
        stats=defaultdict(lambda:[0,0,0]); local=threading.local(); catalog={}
        for module,names in TARGETS.items():
            target=sys.modules.get(module)
            if target is None:continue
            for name in names:
                obj=target
                for segment in name.split('.'):
                    obj=getattr(obj,segment,None)
                code=getattr(inspect.unwrap(obj),'__code__',None)
                if code:catalog[code]=module+'.'+name
        alive=threading.Event();alive.set(); self.running=alive
        def observe(frame,event,arg):
            if not alive.is_set():
                if sys.getprofile() is observe:sys.setprofile(None)
                return
            if event not in ('call','return'):return
            code=frame.f_code
            key=catalog.get(code)
            if key is None:
                # Modules imported after the recording began are matched lazily.
                module=frame.f_globals.get('__name__'); names=TARGETS.get(module)
                if names:
                    qual=getattr(code,'co_qualname',code.co_name)
                    if qual in names:key=module+'.'+qual;catalog[code]=key
                if key is None:return
            if not hasattr(local,'starts'):local.starts={}
            if event=='call':local.starts[id(frame)]=time.perf_counter_ns()
            else:
                start=local.starts.pop(id(frame),None)
                if start is not None:
                    elapsed=time.perf_counter_ns()-start
                    with self.lock:
                        count,total,maximum=stats[key];stats[key]=[count+1,total+elapsed,max(maximum,elapsed)]
        self.stats=stats;self.hook=observe;self.owner=threading.get_ident();self.active=True
        threading.setprofile(observe);sys.setprofile(observe)

    def stop(self):
        if not self.active:return self.latest
        if threading.get_ident()!=self.owner:raise RuntimeError('Останови запись в том потоке, где она началась.')
        self.running.clear()
        if sys.getprofile() is self.hook:sys.setprofile(None)
        if threading.getprofile() is self.hook:threading.setprofile(None)
        self.active=False
        with self.lock:self.latest={k:tuple(v) for k,v in self.stats.items()}
        return self.latest

    def report(self):
        lines=['Вызовы   Всего мс   Пик мс   Среднее мс   Δ среднего мс   Функция']
        for k,(n,total,peak) in sorted(self.latest.items(),key=lambda kv:-kv[1][1]):
            prev=self.previous.get(k);avg=total/n/1e6
            delta='—' if not prev else f'{avg-prev[1]/prev[0]/1e6:+.3f}'
            lines.append(f'{n:6}  {total/1e6:9.2f}  {peak/1e6:7.2f}  {avg:10.3f}  {delta:>13}   {k}')
        return '\n'.join(lines) if self.latest else 'В измеренном интервале завершённых вызовов нет.'

RECORDER=Recorder()
