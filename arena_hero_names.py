"""Resolve public OpenDota hero names without guessing ambiguous abbreviations."""
from __future__ import annotations
import re, unicodedata
from collections import defaultdict

# Community spellings. Targets are canonical English names, never guessed IDs.
ALIASES = {
'Anti-Mage':'am antimage антимаг ам магина', 'Axe':'акс аксе', 'Bane':'бейн бане',
'Bloodseeker':'bs seeker бс сикер блудсикер', 'Crystal Maiden':'cm цм цмка цмочка рилай кристалка',
'Drow Ranger':'dr drow traxex тракса дровка дроу', 'Earthshaker':'es shaker шейкер шейк ертшейкер',
'Juggernaut':'jug jugg jugger джаг джагер джаггер джаггернаут юрнеро', 'Mirana':'мирана потма potm',
'Morphling':'morph морф морфлинг', 'Shadow Fiend':'sf nevermore сф сфчик невермор',
'Phantom Lancer':'pl лансер пл фантомлансер', 'Puck':'пак пакк', 'Pudge':'пудж пуджик pudg',
'Razor':'разор рейзор', 'Sand King':'sk ск сэндкинг сендкинг', 'Storm Spirit':'ss storm шторм штормспирит',
'Sven':'свен', 'Tiny':'тини тайни', 'Vengeful Spirit':'vs venge венга венгафул', 'Windranger':'wr windrunner вр виндрангер виндранер',
'Zeus':'зевс зеус', 'Kunkka':'кунка куннка', 'Lina':'лина', 'Lion':'лион лайон', 'Shadow Shaman':'ss shaman rhasta раста шаман шш',
'Slardar':'слардар', 'Tidehunter':'tide тайд тайдхантер', 'Witch Doctor':'wd doctor вд вдшник доктор',
'Lich':'лич', 'Riki':'рики рикимару', 'Enigma':'энигма енигма', 'Tinker':'тинкер', 'Sniper':'снайпер снайп',
'Necrophos':'necro некр некрофос', 'Warlock':'варлок', 'Beastmaster':'bm бист бистмастер',
'Queen of Pain':'qop queen квопа квоп акаша', 'Venomancer':'veno веник веномансер', 'Faceless Void':'fv void войд фв',
'Wraith King':'wk skeletonking вк леорик вкрайткинг', 'Death Prophet':'dp дп банша баньша',
'Phantom Assassin':'pa mortred па мортра фантомка фантомассасин', 'Pugna':'пугна', 'Templar Assassin':'ta темпларка та ланая темплар',
'Viper':'вайпер випер', 'Luna':'луна', 'Dragon Knight':'dk дк драгоннайт', 'Dazzle':'дазл даззл',
'Clockwerk':'clock клок клокверк', 'Leshrac':'lesh лешрак леший', "Nature's Prophet":'np furion фурион фура',
'Lifestealer':'ls naix найкс гулю гуля лайфстилер', 'Dark Seer':'ds дарксир дс', 'Clinkz':'клинкз клинкс боник',
'Omniknight':'omni омник', 'Enchantress':'ench энча енча', 'Huskar':'хускар', 'Night Stalker':'ns баланар сталкер нс',
'Broodmother':'brood бруда паучиха', 'Bounty Hunter':'bh бх баунти гондар', 'Weaver':'вивер weav',
'Jakiro':'джакиро якиро', 'Batrider':'bat бэтрайдер батрайдер', 'Chen':'чен', 'Spectre':'spec спектра спектр',
'Ancient Apparition':'aa аппарат аа апарат', 'Doom':'дум думбрингер', 'Ursa':'урса',
'Spirit Breaker':'sb bara бара баратрум сб спиритбрейкер', 'Gyrocopter':'gyro гиро гирокоптер', 'Alchemist':'alch алхимик алхим',
'Invoker':'inv инвокер инвок', 'Silencer':'сайленсер сайленс', 'Outworld Destroyer':'od outworlddevourer од одэ обсидиан',
'Lycan':'ликан', 'Brewmaster':'brew брю брюмастер панда', 'Shadow Demon':'sd сд шадоудемон',
'Lone Druid':'ld лд друид медведь', 'Chaos Knight':'ck цк хаоснайт', 'Meepo':'мипо мипарь',
'Treant Protector':'treant трент дерево треант', 'Ogre Magi':'ogre огр огрмаг', 'Undying':'андер андаинг андаин',
'Rubick':'рубик', 'Disruptor':'disrupt дизраптор дисраптор', 'Nyx Assassin':'nyx никс нюкс',
'Naga Siren':'naga нага сирена', 'Keeper of the Light':'kotl kotol котл котёл котел', 'Io':'wisp висп ио',
'Visage':'визаж висаж', 'Slark':'сларк', 'Medusa':'медуза дуза', 'Troll Warlord':'troll тролль троль',
'Centaur Warrunner':'centaur cent кентавр кента', 'Magnus':'магнус магн', 'Timbersaw':'timber тимбер пилорама',
'Bristleback':'bb бб брист бристлбек бристл', 'Tusk':'туск таск', 'Skywrath Mage':'sky sm скай скаймаг петух',
'Abaddon':'аба абаддон абадон', 'Elder Titan':'et титан элдертитан', 'Legion Commander':'lc legion лк лега легионка',
'Techies':'течис течка минер минёр', 'Ember Spirit':'ember es эмбер эмберспирит', 'Earth Spirit':'es earthspirit земля земеля эртспирит',
'Underlord':'pitlord андерлорд питлорд', 'Terrorblade':'tb terror тб терор терорблейд террорблейд', 'Phoenix':'феникс',
'Oracle':'оракл оракул', 'Winter Wyvern':'ww wyvern виверна вайверна', 'Arc Warden':'aw arc арк аркварден',
'Monkey King':'mk monkey мк манки манкикинг', 'Dark Willow':'dw willow белка виллоу', 'Pangolier':'pango панго пангольер',
'Grimstroke':'grim грим гримстроук', 'Hoodwink':'hood худвинк', 'Void Spirit':'vs voidspirit войдспирит',
'Snapfire':'snap снап снапфаер бабка', 'Mars':'марс', 'Dawnbreaker':'db dawn донбрейкер давнбрейкер',
'Marci':'марси марци', 'Primal Beast':'pb primal примал прималбист', 'Muerta':'муэрта муерта',
'Ringmaster':'ring рингмастер', 'Kez':'кез кеза', 'Largo':'ларго',
}
# Ambiguous shared nicknames remain ambiguous; don't silently choose.

def norm(value):
    s=unicodedata.normalize('NFKC',str(value)).casefold().replace('ё','е')
    return ''.join(c for c in s if c.isalnum())

def id_number(value):
    s=str(value).strip()
    return int(s) if re.fullmatch(r'[0-9]{1,5}',s) and 0<int(s)<=10000 else None

class Directory:
    def __init__(self, rows=()):
        self.names={};self.exact=defaultdict(set);self.variants=defaultdict(set)
        for row in rows:
            if not isinstance(row,dict):continue
            i=id_number(row.get('id'));name=row.get('localized_name')
            if i is None or not isinstance(name,str) or not name.strip():continue
            name=name.strip();self.names[i]=name;self.exact[norm(name)].add(i)
            internal=str(row.get('name','')).removeprefix('npc_dota_hero_')
            aliases=row.get('aliases',[])
            if not isinstance(aliases,list):aliases=[]
            words=re.findall(r"[A-Za-z]+",name)
            initials=''.join(w[0] for w in words) if len(words)>1 else ''
            for v in [name,internal,initials,*aliases,*ALIASES.get(name,'').split()]:
                k=norm(v)
                if k:self.variants[k].add(i)
    def candidates(self,value,prefix=True):
        k=norm(value)
        if not k:return []
        if k in self.exact:return sorted(self.exact[k])
        if k in self.variants:return sorted(self.variants[k])
        if prefix and len(k)>=3:return sorted({i for a,ids in self.variants.items() if a.startswith(k) for i in ids})
        return []
    def resolve(self,value):
        i=id_number(value)
        if i is not None:return i # backward compatibility for existing scripts
        ids=self.candidates(value)
        if len(ids)==1:return ids[0]
        if ids:raise ValueError('Неоднозначное имя «'+str(value)+'». Уточни героя: '+', '.join(sorted(self.names[i] for i in ids)[:12]))
        if not self.names:raise ValueError('Справочник героев недоступен. Проверь интернет/OpenDota и повтори запрос.')
        raise ValueError('Герой «'+str(value)+'» не найден. Введи полное английское имя или известное сокращение.')
    def label(self,value):
        return self.names.get(id_number(value), 'Неизвестный герой (ID '+str(value)+')') if value is not None else '—'
    def enrich(self,v):
        if isinstance(v,list):return [self.enrich(x) for x in v]
        if not isinstance(v,dict):return v
        out={}
        for key,x in v.items():
            if key=='hero_id':out['hero']=self.label(x)
            if key=='opponent_id':out['opponent']=self.label(x)
            # Keep original ID for machine-readable JSON; UI report omits it when named.
            out[key]=self.enrich(x)
        return out
