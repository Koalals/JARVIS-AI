"""One music workflow for GUI and voice. No external model downloads on import."""
from pathlib import Path
import json, threading, subprocess, time
import mark5_beats as beats
import mark5_neural as neural

MODES=('ACE-Step 1.5',)
LENGTHS={'4 такта':4,'8 тактов':8,'16 тактов':16,'10 секунд':10,'15 секунд':15,'30 секунд':30,'1 минута':60,'2 минуты':120,'3 минуты':180}
GENRE_PROMPT={'trap':'trap','drill':'UK drill','boom bap':'boom bap hip hop','lofi':'lo-fi hip hop','house':'house','phonk':'phonk'}
LOCK=threading.Lock()

def list_music():
    try:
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
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('music_unified.list_music', _ul2_error)
        raise

def create(mode,genre,bpm,key,length,prompt='',mood='auto',kit='auto',swing=12,seed=None,split=False,auto_open=False,cancel=None,engine=2,export_notes=False):
    try:
        if genre not in GENRE_PROMPT or length not in LENGTHS:raise ValueError('Выбери жанр и длительность.')
        bpm=int(bpm);prompt=prompt.strip()
        if not 30<=bpm<=300 or len(prompt)>750:raise ValueError('BPM 30–300, описание до 750 символов.')
        seconds=LENGTHS[length] if length not in ('4 такта','8 тактов','16 тактов') else max(10,round(LENGTHS[length]*240/bpm))
        text=', '.join(x for x in (prompt,GENRE_PROMPT[genre],mood if mood!='auto' else '',f'{key} minor' if key in beats.KEYS else '',f'{bpm} BPM','instrumental, distinctive arrangement, clean production') if x)
        return create_prompt(text,bpm,seconds,auto_open,cancel)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('music_unified.create', _ul2_error)
        raise

def create_prompt(prompt,bpm,seconds,auto_open=False,cancel=None):
    try:
        import ace_only
        bpm=int(bpm);seconds=int(seconds);prompt=prompt.strip()
        if not 3<=len(prompt)<=1000 or not 30<=bpm<=300 or not 10<=seconds<=600:raise ValueError('Описание 3–1000 символов, BPM 30–300, 10–600 секунд.')
        if not LOCK.acquire(blocking=False):raise ValueError('Другая музыкальная задача уже выполняется.')
        try:
            started=time.perf_counter()
            ace_only.ensure_server(cancel)
            startup=time.perf_counter()-started
            from ultron_tools.latency import record
            record('ACE-Step · запуск или проверка сервера',startup)
            return neural.neural_track(prompt,bpm,seconds,split=False,auto_open=auto_open,cancel=cancel)+f"\nОжидание запуска/проверки сервера: {startup:.1f} с."
        finally:LOCK.release()
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('music_unified.create_prompt', _ul2_error)
        raise
