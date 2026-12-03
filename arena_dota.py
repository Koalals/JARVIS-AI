"""Public post-match Dota 2 analytics. Never touches the game process."""
from __future__ import annotations
import http.client,json,os,re,ssl,threading,time,statistics,collections,math
from urllib.parse import urlencode
from dataclasses import dataclass
from arena_hero_names import Directory, id_number

@dataclass(frozen=True)
class Tool:
    id:str; title:str; group:str; description:str; fields:tuple; run:object; source:str=''
TOOLS=[]
def tool(title,group,desc,fields=(),source=''):
    def decorate(fn):
        TOOLS.append(Tool('D%02d'%(len(TOOLS)+1),title,group,desc,fields,fn,source));return fn
    return decorate
H=('hero_id','Герой (имя / сокращение)',''); A=('account_id','Steam ID / OpenDota ID',''); M=('match_id','ID завершённого матча',''); N=('limit','Количество (1–100)','20'); BR=('bracket','Ранг 1–8 (1 Herald, 8 Immortal)','5'); MIN=('min_games','Минимум матчей','100'); SLOT=('slot','Слот игрока (0–4 / 128–132)','0')
STEAM_OFFSET=76561197960265728
class Cancelled(RuntimeError):pass

def check(event):
    if event and event.is_set():raise Cancelled('Остановлено.')
def integer(v,lo=0,hi=2**63-1):
    s=str(v).strip()
    if not re.fullmatch(r'[0-9]{1,20}',s) or not lo<=int(s)<=hi:raise ValueError(f'Введи целое число от {lo} до {hi}.')
    return int(s)
def num(v,lo=0,hi=1e9):
    x=float(v)
    if not math.isfinite(x) or not lo<=x<=hi:raise ValueError(f'Число должно быть от {lo} до {hi}.')
    return x
def account(v):
    x=integer(v,1,STEAM_OFFSET+2**32-1)
    if x>=STEAM_OFFSET:x-=STEAM_OFFSET
    return integer(x,1,2**32-1)
def limit(p):return integer(p.get('limit',20),1,100)
def hero(p):return integer(p['hero_id'],1,10000)
def slot(p):
    v=integer(p['slot'],0,132)
    if v not in (*range(5),*range(128,133)):raise ValueError('Допустимые слоты: 0–4 и 128–132.')
    return v
def div(n,d):return round(100*n/d,2) if d else None
def avg(xs):return round(statistics.mean(xs),2) if xs else None
def number(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def pick(d,keys):return {k:d.get(k) for k in keys.split()}
def rows(data):
    if not isinstance(data,list) or not all(isinstance(x,dict) for x in data):raise ValueError('Ожидался JSON-массив объектов OpenDota.')
    return data
def obj(data):
    if not isinstance(data,dict):raise ValueError('Ожидался JSON-объект OpenDota.')
    return data
def value(row,key):
    x=row.get(key);return x if number(x) else None
def vals(rs,key):return [r[key] for r in rs if number(r.get(key))]
def match(data):
    d=obj(data)
    if d.get('radiant_win') not in (True,False) or not isinstance(d.get('radiant_win'),bool):raise ValueError('Нет подтверждённого результата завершённого матча.')
    return d
def players(data):return rows(match(data).get('players'))
def choose(data,p):
    v=slot(p)
    for r in players(data):
        if r.get('player_slot')==v:return r
    raise ValueError('Игрок с этим слотом отсутствует в данных.')
def won(r):
    if not isinstance(r.get('radiant_win'),bool) or not isinstance(r.get('player_slot'),int):return None
    return (r['player_slot']<128)==r['radiant_win']
def recents(data):return sorted(rows(data),key=lambda r:r.get('start_time') or 0,reverse=True)
def recent(data,p):return recents(data)[:limit(p)]
def hero_row(data,p):
    for r in rows(data):
        if id_number(r.get('id'))==hero(p):return r
    raise ValueError('ID героя не найден.')
def kda(r):
    k,d,a=(value(r,key) for key in ('kills','deaths','assists'))
    return round((k+a)/max(1,d),2) if None not in (k,d,a) else None
def player_label(r):return pick(r,'player_slot hero_id account_id')
def require(d,key):
    v=d.get(key)
    if v is None:raise ValueError('Поле '+key+' отсутствует. Возможно, реплей не разобран OpenDota.')
    return v

def endpoint(t,p):
    src=t.source
    if src=='heroes':return '/heroes',{}
    if src=='heroStats':return '/heroStats',{}
    if src in ('matchups','items'):return f'/heroes/{hero(p)}/'+('matchups' if src=='matchups' else 'itemPopularity'),{}
    if src=='benchmarks':return '/benchmarks',{'hero_id':hero(p)}
    if src=='match':return f'/matches/{integer(p["match_id"],1)}',{}
    if src in ('profile','wl','recent','pool'):
        return f'/players/{account(p["account_id"])}'+{'profile':'','wl':'/wl','recent':'/recentMatches','pool':'/heroes'}[src],{}
    raise ValueError('Нет источника данных.')

class Client:
    """Fixed HTTPS origin, verified TLS, bounded cache, no background polling."""
    def __init__(self):self.cache={};self.lock=threading.Lock();self.last=0;self.hits=0;self.requests=0
    def get(self,path,params,cancel=None,refresh=False):
        check(cancel); key=(path,tuple(sorted(params.items())))
        with self.lock:
            now=time.monotonic(); cached=self.cache.get(key)
            if not refresh and cached and now-cached[0]<300:
                self.hits+=1;return cached[1], 'Кэш OpenDota (возраст %d с)'%int(now-cached[0])
            pause=max(0,1.1-(now-self.last));self.last=now+pause
        if pause:
            if cancel and cancel.wait(pause):check(cancel)
            elif not cancel:time.sleep(pause)
        q=dict(params);token=os.environ.get('OPENDOTA_API_KEY','').strip()
        if token:q['api_key']=token
        url='/api'+path+('?' + urlencode(q) if q else '')
        conn=http.client.HTTPSConnection('api.opendota.com',timeout=12,context=ssl.create_default_context())
        try:
            conn.request('GET',url,headers={'Accept':'application/json','User-Agent':'ULTRON-ARENA/1.0'})
            r=conn.getresponse()
            if r.status==429:raise RuntimeError('Лимит OpenDota. Подожди и повтори позже.')
            if r.status!=200:raise RuntimeError(f'OpenDota HTTP {r.status}. Проверь ID, доступность данных и лимиты.')
            parts=[];size=0;deadline=time.monotonic()+35
            while True:
                check(cancel)
                if time.monotonic()>deadline:raise TimeoutError('Превышено время получения данных.')
                b=r.read(65536)
                if not b:break
                size+=len(b)
                if size>16*1024*1024:raise ValueError('Ответ API превышает 16 МБ.')
                parts.append(b)
            data=json.loads(b''.join(parts));check(cancel)
            if isinstance(data,dict) and data.get('error'):raise RuntimeError('OpenDota не предоставил данные.')
            with self.lock:
                self.requests+=1
                if len(self.cache)>=16:self.cache.pop(next(iter(self.cache)))
                self.cache[key]=(time.monotonic(),data)
            return data,'OpenDota • получено '+time.strftime('%Y-%m-%d %H:%M:%S')
        except (OSError,http.client.HTTPException) as e:
            check(cancel);raise RuntimeError('Сетевая/TLS ошибка OpenDota. Проверь интернет, часы и доверенные сертификаты. Проверка TLS не отключается.') from e
        finally:conn.close()
CLIENT=Client()

@tool('Справочник героев','Герои','Поиск по имени, сокращению или роли (например SF, Пудж, Invoker). Пустое поле показывает всех.',(('query','Имя / роль',''),), 'heroes')
def heroes(p,d):
    q=p.get('query','').strip().casefold();rs=rows(d);ids=Directory(rs).candidates(q);return [pick(r,'id localized_name primary_attr attack_type roles') for r in rs if not q or id_number(r.get('id')) in ids or q in (str(r.get('localized_name',''))+' '+str(r.get('roles',''))).casefold()]
@tool('Паспорт героя','Герои','Базовые характеристики из OpenDota; не заменяет описание текущего патча.',(H,), 'heroStats')
def stats(p,d):return pick(hero_row(d,p),'id localized_name primary_attr attack_type roles base_health base_mana base_armor base_attack_min base_attack_max move_speed attack_range base_str base_agi base_int str_gain agi_gain int_gain')
@tool('Винрейт по рангам','Герои','Пики, победы и доля побед по 8 рангам; нулевой объём = нет данных.',(H,), 'heroStats')
def brackets(p,d):
    r=hero_row(d,p);return [{'rank':i,'picks':r.get(f'{i}_pick'),'wins':r.get(f'{i}_win'),'winrate_pct':div(r[f'{i}_win'],r[f'{i}_pick']) if number(r.get(f'{i}_pick')) and number(r.get(f'{i}_win')) else None} for i in range(1,9)]
@tool('Рейтинг героев по винрейту','Герои','Сортировка в выбранном ранге с отсечением малой выборки.',(BR,MIN,N), 'heroStats')
def rankings(p,d):
    b=integer(p['bracket'],1,8);minimum=integer(p['min_games'],1,10**9);out=[]
    for r in rows(d):
        n=r.get(f'{b}_pick');w=r.get(f'{b}_win')
        if number(n) and number(w) and n>=minimum:out.append({'id':r.get('id'),'hero':r.get('localized_name'),'games':n,'winrate_pct':div(w,n)})
    return sorted(out,key=lambda r:r['winrate_pct'],reverse=True)[:limit(p)]
@tool('Матчапы и контрпики','Герои','Статистика противников выбранного героя. Низкий винрейт = трудный матчап, не гарантия победы.',(H,MIN,N), 'matchups')
def matchups(p,d):
    m=integer(p['min_games'],1);rs=[{'opponent_id':r.get('hero_id'),'games':r['games_played'],'winrate_pct':div(r['wins'],r['games_played'])} for r in rows(d) if number(r.get('games_played')) and number(r.get('wins')) and r['games_played']>=m];rs.sort(key=lambda r:r['winrate_pct']);return {'hardest':rs[:limit(p)],'easiest':rs[::-1][:limit(p)]}
@tool('Популярные предметы по фазам','Герои','Частоты покупок по стадиям. ID предметов, а не рекомендации и не винрейт.',(H,N), 'items')
def items(p,d):
    return {k:sorted(({'item_id':i,'count':v} for i,v in x.items() if number(v)),key=lambda r:r['count'],reverse=True)[:limit(p)] for k,x in obj(d).items() if isinstance(x,dict)}
@tool('Ориентиры GPM/XPM и других метрик','Герои','Квантили OpenDota для выбранного героя; единицы исходного API.',(H,), 'benchmarks')
def benchmarks(p,d):return require(obj(d),'result')
@tool('Сравнение двух героев','Герои','Сравнение базовых характеристик, без симуляции боя.',(H,('other_id','Второй герой (имя / сокращение)','')), 'heroStats')
def compare(p,d):
    return [stats(p,d),stats({'hero_id':p['other_id']},d)]
@tool('Публичный профиль игрока','Игрок','Публичное имя, Steam ID и rank_tier (если доступны).',(A,), 'profile')
def profile(p,d):
    d=obj(d);return {'profile':pick(obj(d.get('profile') or {}),'account_id personaname steamid'),'rank_tier':d.get('rank_tier'),'leaderboard_rank':d.get('leaderboard_rank')}
@tool('Общий винрейт игрока','Игрок','Победы и поражения в доступной базе OpenDota.',(A,), 'wl')
def winloss(p,d):
    d=obj(d);w=integer(d['win']);l=integer(d['lose']);return {'wins':w,'losses':l,'matches':w+l,'winrate_pct':div(w,w+l)}
@tool('История последних матчей','Игрок','До 20 последних матчей, ограниченных ответом OpenDota.',(A,N), 'recent')
def history(p,d):return [dict(pick(r,'match_id hero_id duration kills deaths assists start_time'),won=won(r)) for r in recent(d,p)]
@tool('Любимые герои игрока','Игрок','Чаще всего сыгранные герои за доступную историю OpenDota: матчи, победы, поражения и винрейт.',(A,N), 'pool')
def pool(p,d):
    rs=[{'hero_id':r.get('hero_id'),'games':r['games'],'wins':r['win'],'losses':r['games']-r['win'],'winrate_pct':div(r['win'],r['games'])} for r in rows(d) if number(r.get('games')) and number(r.get('win')) and r['games']>0 and 0<=r['win']<=r['games']];return sorted(rs,key=lambda r:(-r['games'],-r['wins'],str(r['hero_id'])))[:limit(p)]
@tool('Форма игрока','Игрок','Средний KDA, GPM, XPM и винрейт недавней выборки, если поля доступны.',(A,N), 'recent')
def form(p,d):
    rs=recent(d,p);results=[won(r) for r in rs if won(r) is not None];return {'matches':len(rs),'known_results':len(results),'winrate_pct':div(sum(results),len(results)),'mean_kda':avg([kda(r) for r in rs if kda(r) is not None]),**{k:avg(vals(rs,k)) for k in ('kills','deaths','assists','gold_per_min','xp_per_min','duration')}}
@tool('Серии побед и поражений','Игрок','Текущая серия и максимальные серии в доступной выборке.',(A,N), 'recent')
def streak(p,d):
    r=[won(x) for x in recent(d,p)];runs=[]
    for x in r:
        if runs and runs[-1][0]==x:runs[-1][1]+=1
        else:runs.append([x,1])
    return {'latest':runs[0] if runs else None,'max_win':max((n for x,n in runs if x is True),default=0),'max_loss':max((n for x,n in runs if x is False),default=0)}
@tool('Победы против поражений: метрики','Игрок','Средние показатели в выигранных и проигранных матчах, без вывода о причинности.',(A,N), 'recent')
def split(p,d):
    rs=recent(d,p);return {name:{'matches':len(group),**{k:avg(vals(group,k)) for k in ('kills','deaths','assists','gold_per_min','xp_per_min','duration')}} for name,group in [('wins',[r for r in rs if won(r) is True]),('losses',[r for r in rs if won(r) is False])]}
@tool('Паспорт матча','Матч','Результат, продолжительность, режим, патч и счёт завершённой игры.',(M,), 'match')
def overview(p,d):return pick(match(d),'match_id radiant_win duration game_mode lobby_type patch radiant_score dire_score start_time')
@tool('Таблица игроков KDA','Матч','Данные всех игроков, включая KDA и участие в убийствах при наличии счёта.',(M,), 'match')
def scoreboard(p,d):
    m=match(d);out=[]
    for r in players(d):
        sc=m.get('radiant_score' if r.get('player_slot',255)<128 else 'dire_score');k=value(r,'kills');a=value(r,'assists');out.append(dict(player_label(r),**pick(r,'kills deaths assists'),kda=kda(r),kill_participation_pct=div(k+a,sc) if None not in (k,a) and number(sc) else None))
    return out
@tool('Экономика игроков','Матч','GPM, XPM, ластхиты, денай и итоговая стоимость инвентаря.',(M,), 'match')
def economy(p,d):return [dict(player_label(r),**pick(r,'gold_per_min xp_per_min last_hits denies net_worth total_gold total_xp')) for r in players(d)]
@tool('Преимущество золота и опыта','Матч','Поминуточное преимущество Radiant и точки максимального перевеса.',(M,), 'match')
def advantage(p,d):
    d=match(d);out={}
    for k in ('radiant_gold_adv','radiant_xp_adv'):
        a=d.get(k)
        if isinstance(a,list) and a and all(number(x) for x in a):out[k]={'series':a,'max_radiant':max(a),'minute_max':a.index(max(a)),'min_radiant':min(a),'minute_min':a.index(min(a))}
    if not out:raise ValueError('Нет поминутной статистики разобранного реплея.')
    return out
@tool('История покупок игрока','Матч','Время и ключи предметов из purchase_log разобранного матча.',(M,SLOT), 'match')
def purchases(p,d):return [pick(r,'time key') for r in rows(require(choose(d,p),'purchase_log'))]
@tool('Прокачка способностей','Матч','Порядок ability_upgrades_arr по уровням. Показывает числовые ID способностей.',(M,SLOT), 'match')
def abilities(p,d):
    a=require(choose(d,p),'ability_upgrades_arr');return [{'upgrade_number':i,'ability_id':v} for i,v in enumerate(a,1)]
@tool('Журнал убийств игрока','Матч','Время и цель убийств из kills_log (если реплей разобран).',(M,SLOT), 'match')
def kills(p,d):return [pick(r,'time key') for r in rows(require(choose(d,p),'kills_log'))]
@tool('Объекты карты','Матч','Рошан, башни и другие события objectives из завершённой игры.',(M,), 'match')
def objectives(p,d):return [pick(r,'time type key team slot player_slot') for r in rows(require(match(d),'objectives'))]
@tool('Результат стадии линий','Матч','lane_role, lane_efficiency_pct, last hits и denies; только доступные данные.',(M,), 'match')
def lanes(p,d):return [dict(player_label(r),**pick(r,'lane_role lane_efficiency_pct last_hits denies')) for r in players(d)]
@tool('Таймлайн командных боёв','Матч','Интервалы боёв и число смертей в разобранном матче.',(M,), 'match')
def fights(p,d):return [pick(r,'start end last_death deaths') for r in rows(require(match(d),'teamfights'))]
@tool('Урон и лечение','Матч','Сравнение hero_damage, tower_damage, hero_healing по игрокам.',(M,), 'match')
def damage(p,d):return [dict(player_label(r),**pick(r,'hero_damage tower_damage hero_healing')) for r in players(d)]
@tool('Финальный инвентарь','Матч','ID предметов по 6 слотам, рюкзак и нейтральный предмет.',(M,), 'match')
def inventory(p,d):return [dict(player_label(r),items=[r.get(f'item_{i}') for i in range(6)],backpack=[r.get(f'backpack_{i}') for i in range(3)],neutral=r.get('item_neutral')) for r in players(d)]
@tool('Тренировка ластхитов','Тренировка','Факт против личной цели; без предположений о количестве доступных крипов.',(('minutes','Минуты','10'),('last_hits','Ластхиты','55'),('target','Цель к этому времени','70')))
def cs(p,d):
    m=num(p['minutes'],.1,1000);a=integer(p['last_hits'],0,100000);t=integer(p['target'],1,100000);return {'last_hits_per_min':round(a/m,2),'target_per_min':round(t/m,2),'gap':t-a,'target_pct':div(a,t)}
@tool('Тренировка фарма GPM','Тренировка','Сколько золота в минуту нужно на оставшемся интервале для личной цели.',(('elapsed','Уже сыграно минут','10'),('gold','Накоплено золота','4000'),('deadline','Целевая минута','20'),('target_gold','Цель общего заработка','9000')))
def farming(p,d):
    elapsed=num(p['elapsed'],0,1000);end=num(p['deadline'],.1,1000);a=num(p['gold']);target=num(p['target_gold']);
    if end<=elapsed:raise ValueError('Целевая минута должна быть позже текущей.')
    return {'required_gpm_remaining':round(max(0,target-a)/(end-elapsed),2),'gold_remaining':max(0,target-a),'minutes_remaining':end-elapsed}
@tool('План тренировки по ролям','Тренировка','Личный тренировочный план до матча; не автоматизирует игру.',(('role','Позиция 1–5','1'),('minutes','Время тренировки','30')))
def training(p,d):
    role=integer(p['role'],1,5);minutes=integer(p['minutes'],10,180);tasks={1:['Ластхиты без соперника','Маршруты фарма на пустой карте','Разбор 2 смертей после игры'],2:['Ластхиты и контроль крипов','Перемещения по карте в демо','Разбор решений по таймингу'],3:['Контроль линии и агра крипов','Позиционирование в демо','Разбор первых драк'],4:['Тренировка отвода и стака в лобби','Маршруты перемещений','Разбор помощи союзникам'],5:['Тренировка безопасной позиции','Отводы и обзор в лобби','Разбор потраченных ресурсов']}[role];n=minutes//3;return [{'minutes':v,'drill':x} for v,x in zip((n,n,minutes-2*n),tasks)]

assert len(TOOLS)==30

def _needs_names(v):
    if isinstance(v,dict):return any(k in ('hero_id','opponent_id') or _needs_names(x) for k,x in v.items())
    if isinstance(v,list):return any(_needs_names(x) for x in v)
    return False

def execute(tool,p,*,data=None,client=None,cancel=None,refresh=False):
    check(cancel);client=client or CLIENT;p=dict(p);offline=data is not None
    directory=None
    def get_directory():
        nonlocal directory
        if directory is not None:return directory
        if tool.source in ('heroStats','heroes') and isinstance(data,list):
            directory=Directory(data)
        elif offline:
            # Never initiate a network request for imported offline data.
            directory=Directory()
        else:
            entries,_=client.get('/heroes',{},cancel,False)
            directory=Directory(rows(entries))
        return directory
    if tool.source:
        # Catalog endpoints have no hero ID in the URL: fetch once, resolve from the returned rows.
        catalog=tool.source in ('heroStats','heroes')
        if catalog and data is None:
            path,q=endpoint(tool,p);data,source=client.get(path,q,cancel,refresh)
        else:source='Локальный JSON • источник не проверен' if offline else ''
        for k in ('hero_id','other_id'):
            if k in p and id_number(p[k]) is None:p[k]=str(get_directory().resolve(p[k]))
        if not catalog:
            path,q=endpoint(tool,p)
            if data is None:data,source=client.get(path,q,cancel,refresh)
        if tool.source=='match' and isinstance(data,dict) and data.get('match_id') is not None and str(data['match_id'])!=str(integer(p['match_id'],1)):raise ValueError('ID в данных не совпадает с запрошенным матчем.')
    else:source='Локальный расчёт'
    result=tool.run(p,data);check(cancel)
    out={'source':source,'action':tool.title,'result':result}
    if _needs_names(result):
        try:directory=get_directory()
        except Cancelled:raise
        except (RuntimeError,ValueError,OSError) as exc:
            check(cancel);directory=Directory();out['hero_names_note']='Справочник героев недоступен: '+str(exc)
        if directory.names:out['result']=directory.enrich(result)
        else:
            out.setdefault('hero_names_note','Имена героев недоступны для этих данных. Числовые ID сохранены.')
            out['result']=directory.enrich(result)
    check(cancel)
    return out
