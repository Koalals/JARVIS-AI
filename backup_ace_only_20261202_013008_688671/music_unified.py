"""One music workflow for GUI and voice. No external model downloads on import."""
from pathlib import Path
import json, threading, subprocess
import mark5_beats as beats
import mark5_neural as neural

MODES=('Авто','Быстрый бит','ИИ-мелодия (MIDI-GPT)','ИИ-трек (ACE-Step)')
LENGTHS={'4 такта':4,'8 тактов':8,'16 тактов':16,'30 секунд':30,'1 минута':60,'2 минуты':120,'3 минуты':180}
GENRE_PROMPT={'trap':'trap','drill':'UK drill','boom bap':'boom bap hip hop','lofi':'lo-fi hip hop','house':'house','phonk':'phonk'}
LOCK=threading.Lock()

def list_music():
    rows=[]
    for root in (beats.LIBRARY,neural.LIBRARY):
        if not root.is_dir():continue
        for folder in sorted(root.iterdir(),reverse=True)[:500]:
            if not folder.is_dir() or folder.is_symlink() or not (folder/'mix.wav').is_file():continue
            try:
                cfgpath=folder/'recipe.json'
                if cfgpath.is_file():
                    cfg=beats.load_recipe(cfgpath);engine='MIDI-GPT' if (folder/'neural_melody.json').is_file() else 'Sound Engine';length=str(cfg['bars'])+' т.'
                else:
                    cfg=json.loads((folder/'neural.json').read_text(encoding='utf-8'));engine='ACE-Step';length=f"{float(cfg['seconds']):.0f} с"
                project='Есть' if neural.valid_flp(folder/'JARVIS_Track.flp') else 'Нет'
                rows.append(dict(folder=folder,engine=engine,bpm=int(cfg['bpm']),length=length,project=project,config=cfg))
            except (OSError,ValueError,TypeError,KeyError):continue
    return sorted(rows,key=lambda x:x['folder'].name,reverse=True)[:200]

def midi_available():
    py=neural.python_for('midi_env')
    if not py.is_file():return False
    try:
        result=subprocess.run([str(py),'-c',"import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('midigpt') else 1)"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=False)
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):return False


def choose_mode(mode,prompt,length,ace,midi):
    if mode not in MODES or length not in LENGTHS:raise ValueError('Выбери режим и длительность из списка.')
    long=length not in ('4 такта','8 тактов','16 тактов')
    if mode==MODES[0]:
        if long or prompt.strip():
            if not ace:raise ValueError('Для описания музыки и длинного трека нужен запущенный ACE-Step. Открой «Настройки музыки» или очисти описание и выбери 4/8/16 тактов.')
            return MODES[3]
        return MODES[2] if midi else MODES[1]
    if long and mode!=MODES[3]:raise ValueError('Для треков от 30 секунд выбери Авто или ИИ-трек (ACE-Step). Быстрый и MIDI-режимы поддерживают 4/8/16 тактов.')
    if prompt.strip() and mode!=MODES[3]:raise ValueError('Текстовое описание использует только ACE-Step. Выбери ИИ-трек или очисти описание.')
    if mode==MODES[3] and not ace:raise ValueError('ACE-Step не отвечает. Запусти его в настройках музыки.')
    if mode==MODES[2] and not midi:raise ValueError('MIDI-GPT не установлен. Установи модель в настройках музыки.')
    return mode

def create(mode,genre,bpm,key,length,prompt='',mood='auto',kit='auto',swing=12,seed=None,split=True,auto_open=False,cancel=None,engine=2,export_notes=True):
    bpm=int(bpm);prompt=prompt.strip()
    if genre not in beats.GENRES or not 30<=bpm<=300 or len(prompt)>750:raise ValueError('Выбери жанр, BPM 30–300, описание до 750 символов.')
    if not LOCK.acquire(blocking=False):raise ValueError('Другая музыкальная задача уже выполняется.')
    try:
        beats.check(cancel)
        needs_ace=mode==MODES[3] or mode==MODES[0] and (prompt or length not in ('4 такта','8 тактов','16 тактов'))
        selected=choose_mode(mode,prompt,length,neural.ace_ready() if needs_ace else False,midi_available() if mode in (MODES[0],MODES[2]) and not needs_ace else False)
        if selected==MODES[3]:
            seconds=LENGTHS[length] if length not in ('4 такта','8 тактов','16 тактов') else max(10,round(LENGTHS[length]*240/bpm))
            text=', '.join(x for x in (prompt,GENRE_PROMPT[genre],mood if mood!='auto' else '',f'{key} minor' if key in beats.KEYS else '',f'{bpm} BPM') if x)
            # ACE-Step chooses actual timing and key; these fields are requests, not guarantees.
            return selected+'\n'+neural.neural_track(text,bpm,seconds,split,auto_open,cancel)
        cfg=beats.recipe(genre,bpm,key,LENGTHS[length],seed,swing,engine=engine if selected==MODES[1] else 2,kit=kit,mood=mood)
        folder=neural.midi_melody(cfg,cancel) if selected==MODES[2] else beats.generate(cfg,cancel)
        result=selected+'\nБит: '+str(folder)+'\n'+neural.export_report(folder,bpm,cancel,auto_open)
        if export_notes and (folder/'beat.mid').is_file() and not (cancel and cancel.is_set()):result+='\n'+neural.export_report(folder,bpm,cancel,False,'midi')
        return result
    finally:LOCK.release()
