"""Offline second-pass English recognition for explicit music requests only."""
from __future__ import annotations
import json
import logging
import re
import threading
from collections import deque
from pathlib import Path

LOG = logging.getLogger(__name__)
MODEL_NAME = 'vosk-model-small-en-us-0.15'
MODEL_PATH = Path(__file__).resolve().parent / 'models' / MODEL_NAME
_MODEL = None
_LOCK = threading.Lock()

# These are exact, curated phonetic aliases, not general Russian transliteration.
ALIASES = {
    'Smells Like Teen Spirit': ['смелс лайк тин спирит', 'смэллс лайк тин спирит', 'смеллс лайк тин спирит', 'смэлс лайк тин спирит', 'смелс лайк тим спирит', 'смелс лайк тин сприт', 'смеллс лайк тийн спирит', 'смелс лайк тин спири', 'смелс лайк тень спирит', 'смелс лайк тин спирет', 'с мел с лайк тин спирит', 'смелс лайк тин спирид', 'смел лайк тин спирит', 'смэлс лайк тийн спирит', 'смелс лайк тин спиритс', 'smells like teen spirit'],
    'Nirvana Smells Like Teen Spirit': ['нирвана смелс лайк тин спирит', 'нирвана смеллс лайк тин спирит', 'нирвана смэлс лайк тин спирит', 'нирвана смэллс лайк тин спирит'],
    '50 Cent': ['фифти сент', 'фифти цент', 'фифти сэнт', 'пятьдесят сент', '50 cent'],
    'Ayo Technology': ['айо текнолоджи', 'эйо текнолоджи', 'айо технолоджи'],
    'In Da Club': ['ин да клаб', 'ин да клуб', 'ин дэ клаб'],
    'Candy Shop': ['кенди шоп', 'кэнди шоп', 'кэнди шап'],
    'Blinding Lights': ['блайндинг лайтс', 'блэндинг лайтс', 'блайндин лайтс', 'блайндинг лайт'],
    'The Weeknd': ['зе викенд', 'зэ викенд', 'викенд', 'the weeknd'],
    'Linkin Park': ['линкин парк', 'линкин парка'],
    'Numb': ['намб'],
    'Linkin Park Numb': ['линкин парк намб'],
    'Rammstein Du Hast': ['рамштайн ду хаст', 'раммштайн ду хаст'],
    'In the End': ['ин зе энд', 'ин зе енд', 'ин зэ энд'],
    'Du Hast': ['ду хаст', 'ду хас', 'ду гаст'],
    'Rammstein': ['рамштайн', 'раммштайн', 'рамштеин'],
    'Radiohead': ['радиохед', 'радиохэд', 'рейдиохед'],
    'Bohemian Rhapsody': ['богемиан рапсоди', 'богемиан рэпсоди', 'бохимиан рапсоди'],
    'Never Gonna Give You Up': ['невер гонна гив ю ап', 'нэвер гонна гив ю ап'],
}

def key(s):
    return ' '.join(re.findall(r'[^\W_]+',s.casefold().replace('ё','е')))

LOOKUP={key(alias): title for title,aliases in ALIASES.items() for alias in [title,*aliases]}


def canonical_title(title):
    return LOOKUP.get(key(title),title)

# Only the title slot of an already wake-gated explicit command may change.
# An optional "английский трек" lets the user explicitly select English ASR.
PATTERN=re.compile(r'^(?P<verb>\s*(?:включи|поставь|сыграй|найди|запусти)\s+(?:мне\s+)?)(?P<english>английск(?:ий|ую)\s+)?(?P<kind>трек|песню|песня|композицию)\s+(?P<title>.+?)\s*$',re.I)
SPECIAL={'следующий трек','предыдущий трек','следующую песню','предыдущую песню'}


def model_ready(path=MODEL_PATH):
    return all((path / p).is_file() for p in ('am/final.mdl','conf/model.conf','graph/HCLr.fst','graph/Gr.fst'))


def get_model():
    global _MODEL
    with _LOCK:
        if _MODEL is None and model_ready():
            from vosk import Model
            _MODEL=Model(str(MODEL_PATH))
        return _MODEL


def preload():
    try:
        get_model()
    except Exception:
        LOG.debug('English track recognizer unavailable',exc_info=True)


class AudioTail:
    """Bounded RAM-only tail, indexed by the samples actually fed to Vosk."""
    def __init__(self,rate,seconds=24):
        self.rate=int(rate);self.limit=self.rate*2*seconds
        self.data=deque();self.end=0;self.size=0
    def push(self,data):
        data=bytes(data);self.data.append(data);self.end+=len(data);self.size+=len(data)
        while self.size>self.limit and self.data:
            self.size-=len(self.data.popleft())
    def section(self,start,end):
        base=self.end-self.size
        a=round(start*self.rate)*2;b=round(end*self.rate)*2
        if a<base or b>a+self.limit or b>self.end+self.rate//5 or b<=a:return b''
        return b''.join(self.data)[a-base:min(b,self.end)-base]


def english_words(audio,rate):
    model=get_model()
    if model is None:return []
    from vosk import KaldiRecognizer
    rec=KaldiRecognizer(model,rate);rec.SetWords(True)
    words=[]
    step=max(800,rate//5*2)
    for i in range(0,len(audio),step):
        if rec.AcceptWaveform(audio[i:i+step]):
            words.extend(json.loads(rec.Result()).get('result',[]))
    words.extend(json.loads(rec.FinalResult()).get('result',[]))
    return words


def average(words):
    return sum(float(w.get('conf',0)) for w in words)/len(words) if words else 0


def correction(command,raw,details,tail):
    """Return a corrected music command; never guess by translating all speech."""
    m=PATTERN.fullmatch(command)
    if not m:return command
    title=m.group('title'); forced=bool(m.group('english'))
    prefix=m.group('verb')+m.group('kind')+' '
    fixed=canonical_title(title)
    if fixed!=title:return prefix+fixed
    # Never alter a title already typed/recognized in Latin script.
    if not re.search(r'[а-яё]',title,re.I):return prefix+title
    words=details.get('result',[])
    if tail is None or not words:return prefix+title
    # Use Russian word timing to cut off the wake word and command prefix.
    raw_tokens=key(raw).split(); title_tokens=key(title).split()
    if not title_tokens or len(words)!=len(raw_tokens) or raw_tokens[-len(title_tokens):]!=title_tokens:return prefix+title
    selected=words[-len(title_tokens):]
    try:
        start=float(selected[0]['start']);end=float(selected[-1]['end'])
        start=max(0,start-.04)
        # Include a little ending audio for English consonants, never other phrases.
        audio=tail.section(start,end+.12)
        if not audio:return prefix+title
        eng=english_words(audio,tail.rate)
        if not eng:return prefix+title
        text=' '.join(str(w.get('word','')) for w in eng).strip()
        if not text or not re.fullmatch(r"[a-z0-9][a-z0-9 '\-]*",text,re.I):return prefix+title
        en_conf=average(eng); ru_conf=average(selected)
        known=canonical_title(text)
        if known!=text and en_conf>=.68:
            return prefix+known
        if forced and en_conf>=.65:
            return prefix+text
        # Confidence scores are heuristic, not calibrated across languages.
        # Conservative threshold protects Russian song names from random English.
        if len(eng)>=2 and en_conf>=.85 and min(float(w.get('conf',0)) for w in eng)>=.55 and en_conf>=ru_conf+.10:
            return prefix+text
    except Exception:
        LOG.debug('Track title second-pass recognition failed',exc_info=True)
    return prefix+title


# JARVIS_MUSIC_CDP_V9: exact artist aliases
LOOKUP.update({'tv girl': 'TV Girl', 'тиви герл': 'TV Girl', 'ти ви герл': 'TV Girl', 'тиви гел': 'TV Girl', 'ти ви гел': 'TV Girl', 'тви герл': 'TV Girl', 'тв герл': 'TV Girl', 'ти ви girl': 'TV Girl', 'tv герл': 'TV Girl', 't v girl': 'TV Girl', 'tee vee girl': 'TV Girl', '50 cent': '50 Cent', 'фифти сент': '50 Cent', 'фифти цент': '50 Cent', 'фифти сэнт': '50 Cent', 'пятьдесят сент': '50 Cent', 'fifty cent': '50 Cent', 'radiohead': 'Radiohead', 'радиохед': 'Radiohead', 'радиохэд': 'Radiohead', 'рейдиохед': 'Radiohead', 'linkin park': 'Linkin Park', 'линкин парк': 'Linkin Park', 'линкин парка': 'Linkin Park', 'rammstein': 'Rammstein', 'рамштайн': 'Rammstein', 'раммштайн': 'Rammstein', 'рамштеин': 'Rammstein', 'the weeknd': 'The Weeknd', 'зе викенд': 'The Weeknd', 'зэ викенд': 'The Weeknd', 'викенд': 'The Weeknd', 'nirvana': 'Nirvana', 'нирвана': 'Nirvana', 'eminem': 'Eminem', 'эминем': 'Eminem', 'еминем': 'Eminem', 'arctic monkeys': 'Arctic Monkeys', 'арктик манкис': 'Arctic Monkeys', 'арктик манкиз': 'Arctic Monkeys', 'deftones': 'Deftones', 'дефтонс': 'Deftones', 'дефтоунс': 'Deftones', 'дефтонз': 'Deftones', 'lana del rey': 'Lana Del Rey', 'лана дель рей': 'Lana Del Rey', 'лана дел рей': 'Lana Del Rey', 'kanye west': 'Kanye West', 'канье вест': 'Kanye West', 'канье уэст': 'Kanye West', 'tyler the creator': 'Tyler, The Creator', 'тайлер зе креатор': 'Tyler, The Creator', 'тайлер зе криейтор': 'Tyler, The Creator', 'the neighbourhood': 'The Neighbourhood', 'зе нейборхуд': 'The Neighbourhood', 'зе нейбэрхуд': 'The Neighbourhood', 'cigarettes after sex': 'Cigarettes After Sex', 'сигаретс афтер секс': 'Cigarettes After Sex', 'сигаретс афтер сэкс': 'Cigarettes After Sex'})


# JARVIS_MUSIC_V96_PLAYLIST_SPEECH
_v96_previous_correction = correction
def correction(command,raw,details,tail):
    match=PATTERN.fullmatch(command)
    if match:
        from jarvis_music_v9 import playlist_lookup, ARTIST_LOOKUP, alias_key
        title=match.group('title')
        try:
            fixed=ARTIST_LOOKUP.get(alias_key(title))
            if fixed:return match.group('verb')+match.group('kind')+' '+fixed
            found=playlist_lookup(title)
            if found and found[0]=='track':
                return match.group('verb')+match.group('kind')+' '+found[1]+(' '+found[2][0] if found[2] else '')
            if found and found[0]=='artist':return match.group('verb')+match.group('kind')+' '+found[1]
        except Exception:
            LOG.debug('Playlist pronunciation matching failed',exc_info=True)
    return _v96_previous_correction(command,raw,details,tail)

# JARVIS_TITLE_SPEECH_962
_title_priority_previous_correction = correction
def correction(command, raw, details, tail):
    match = PATTERN.fullmatch(command)
    if match:
        from jarvis_music_artist_fix import personal_pair
        pair = personal_pair(match.group('title'))
        if pair:
            return match.group('verb') + match.group('kind') + ' ' + pair[0] + ' ' + pair[1]
    return _title_priority_previous_correction(command, raw, details, tail)
