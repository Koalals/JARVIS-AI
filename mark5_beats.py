"""Original procedural music; standard library MIDI type 1 and aligned PCM stems."""
from __future__ import annotations
import math, random, struct, wave, json, os, re, subprocess, shutil, tempfile, time
from array import array
from pathlib import Path
from datetime import datetime
import mark5_sound_engine as sound
ROOT=Path(__file__).resolve().parent
LIBRARY=ROOT/'jarvis_beats'
RATE=44100; PPQ=480
GENRES={'trap':140,'drill':142,'boom bap':90,'lofi':78,'house':124,'phonk':150}
KEYS={'C':0,'C#':1,'D':2,'D#':3,'E':4,'F':5,'F#':6,'G':7,'G#':8,'A':9,'A#':10,'B':11}
PARTS=('kick','snare','hihat','bass','chords','melody')
CHANNEL={'kick':9,'snare':9,'hihat':9,'bass':0,'chords':1,'melody':2}
PROGRAM={'bass':38,'chords':4,'melody':10}
DRUM={'kick':36,'snare':38,'hihat':42}

def check(cancel):
    if cancel is not None and cancel.is_set():raise ValueError('Генерация отменена.')

def recipe(genre='trap',bpm=None,key='A',bars=8,seed=None,swing=0,engine=2,kit='auto',mood='auto'):
    genre=genre.lower().strip();key=key.upper().strip();bpm=int(bpm or GENRES.get(genre,0));bars=int(bars);swing=int(swing)
    if genre not in GENRES or key not in KEYS or not 60<=bpm<=190 or bars not in (4,8,16) or not 0<=swing<=30:raise ValueError('Жанр из списка; BPM 60–190; 4/8/16 тактов; тональность C–B; swing 0–30%.')
    seed=random.SystemRandom().randrange(2**32) if seed is None or seed=='' else int(seed)
    if not 0<=seed<2**32:raise ValueError('Seed 0–4294967295.')
    engine=int(engine)
    if engine not in (1,2) or kit not in sound.KITS or mood not in sound.MOODS:raise ValueError('Unknown engine, kit or mood.')
    return dict(genre=genre,bpm=bpm,key=key,bars=bars,seed=seed,swing=swing,engine=engine,kit=kit,mood=mood)

def load_recipe(path):
    data=json.loads(Path(path).read_text(encoding='utf-8'));data.setdefault('engine',1);return recipe(**data)

def arrange(cfg):
    if cfg.get('engine',1)==2:return sound.arrange(cfg,KEYS)
    return legacy_arrange(cfg)

def legacy_arrange(cfg):
    r=random.Random(cfg['seed']);g=cfg['genre'];root=KEYS[cfg['key']];events={p:[] for p in PARTS}
    def add(part,start,note,dur,vel):
        start=int(start);dur=min(int(dur),cfg['bars']*PPQ*4-start)
        if dur>0:events[part].append((start,note,dur,max(1,min(127,int(vel)))))
    def step(b,s):return b*1920+s*120+(round(120*cfg['swing']/100) if s%2 else 0)
    prog=[0,5,7,3] if g in ('house','lofi') else [0,8,3,7]
    for b in range(cfg['bars']):
        base=b*1920;degree=prog[b%4];low=24+root+degree;chord=60+root+degree;minor=degree in (0,5,7);third=3 if minor else 4
        kicks={'trap':[0,6,10,14],'drill':[0,3,10,13],'boom bap':[0,7,10],'lofi':[0,6,10],'house':[0,4,8,12],'phonk':[0,4,7,10,12]}[g][:]
        if b%2 and g!='house':kicks=sorted(set(kicks+[15]))
        snares=[8] if g in ('trap','drill') else [4,12]
        for s in kicks:add('kick',step(b,s),36,105,r.randint(100,120))
        for s in snares:add('snare',step(b,s),38,130,r.randint(96,114))
        for s in range(0,16,1 if g in ('drill','phonk') else 2):
            add('hihat',step(b,s),42,55,r.randint(47,85) if s%4 else r.randint(78,100))
        if g in ('trap','drill') and b%2:add('hihat',base+1740,42,45,68)
        for i,s in enumerate(kicks):
            n=low+(12 if g=='drill' and i==len(kicks)-1 and b%2 else 0)
            nxt=step(b,kicks[i+1]) if i+1<len(kicks) else base+1920
            add('bass',step(b,s),n,max(60,nxt-step(b,s)-25),r.randint(78,108))
        for s in ([0,8] if g=='house' else [0]):
            for n in (chord,chord+third,chord+7,chord+12):add('chords',step(b,s),n,850 if g=='house' else 1780,58+r.randint(-5,5))
        for s in ([0,3,7,10,14] if g in ('drill','phonk') else [0,4,7,12]):
            note=chord+r.choice([0,third,7,12,12+third]);add('melody',step(b,s),note,210 if s in (3,7,14) else 350,r.randint(64,92))
    return events

def vlq(n):
    b=[n&127];n>>=7
    while n:b.insert(0,(n&127)|128);n>>=7
    return bytes(b)

def track(items,end):
    result=bytearray();last=0
    for at,order,data in sorted(items,key=lambda e:(e[0],e[1])):result+=vlq(at-last)+data;last=at
    result+=vlq(max(0,end-last))+b'\xff\x2f\x00'
    return b'MTrk'+struct.pack('>I',len(result))+result

def midi(path,cfg,events,parts):
    end=cfg['bars']*1920;tempo=round(60_000_000/cfg['bpm']);tracks=[track([(0,0,b'\xff\x51\x03'+tempo.to_bytes(3,'big')),(0,1,b'\xff\x58\x04\x04\x02\x18\x08')],end)]
    for part in parts:
        name=part.encode('ascii');ch=CHANNEL[part];items=[(0,-2,b'\xff\x03'+vlq(len(name))+name)]
        if part in PROGRAM:items.append((0,-1,bytes([0xc0|ch,PROGRAM[part]])))
        for at,n,d,v in events[part]:items.extend([(at,1,bytes([0x90|ch,n,v])),(at+d,0,bytes([0x80|ch,n,0]))])
        tracks.append(track(items,end))
    path.write_bytes(b'MThd'+struct.pack('>IHHH',6,1,len(tracks),PPQ)+b''.join(tracks))

def fl_script(path,part,events):
    # FL's documented score.PPQ and addNote API. The user must run the script.
    notes=repr(events[part]);source=(
        '# JARVIS original beat: '+part+'\n'
        '# Add notes only to an empty Piano Roll. No filesystem/network access.\n'
        'import flpianoroll as flp\n'
        'NOTES = '+notes+'\n\n'
        'def createDialog():\n'
        '    return flp.ScriptDialog("JARVIS '+part+'", "Add original notes to an EMPTY Piano Roll. Set the project BPM first.")\n\n'
        'def apply(form):\n'
        '    if flp.score.noteCount != 0:\n'
        '        return\n'
        '    for at, pitch, duration, velocity in NOTES:\n'
        '        note = flp.Note()\n'
        '        note.number = pitch\n'
        '        note.time = round(at * flp.score.PPQ / 480)\n'
        '        note.length = max(1, round(duration * flp.score.PPQ / 480))\n'
        '        note.velocity = velocity / 127\n'
        '        flp.score.addNote(note)\n'
    )
    compile(source,str(path),'exec');path.write_text(source,encoding='utf-8')

def synth(part,n,dur,rng):
    pi=math.pi;f=440*2**((n-69)/12);N=max(1,int(dur*RATE));samples=array('f')
    for i in range(N):
        t=i/RATE;a=min(1,i/max(1,.004*RATE));tail=min(1,(N-i)/max(1,.035*RATE));env=a*tail
        if part=='kick':x=.93*math.sin(2*pi*(48*t+5*(1-math.exp(-t*40))))*math.exp(-t*15)
        elif part=='snare':x=(.65*rng.uniform(-1,1)+.32*math.sin(2*pi*185*t))*math.exp(-t*18)
        elif part=='hihat':x=rng.uniform(-1,1)*math.sin(2*pi*7013*t)*math.exp(-t*48)*.55
        elif part=='bass':x=(math.sin(2*pi*f*t)+.18*math.sin(4*pi*f*t))*.64
        elif part=='chords':x=(math.sin(2*pi*f*t)+.24*math.sin(4*pi*f*t))*.23*math.exp(-t*.8)
        else:x=(math.sin(2*pi*f*t)+.38*math.sin(4*pi*f*t)+.15*math.sin(6*pi*f*t))*.35*math.exp(-t*4)
        samples.append(x*env)
    return samples

def wav(path,samples,gain):
    pcm=array('h',(max(-32767,min(32767,round(s*gain*32767))) for s in samples))
    if __import__('sys').byteorder!='little':pcm.byteswap()
    with wave.open(str(path),'wb') as w:w.setparams((1,2,RATE,len(pcm),'NONE','not compressed'));w.writeframes(pcm.tobytes())

def generate(cfg,cancel=None,library=None):
    cfg=recipe(**cfg)
    if cfg['engine']==1:return legacy_generate(cfg,cancel,library)
    return generate_v2(cfg,cancel,library)

def legacy_generate(cfg,cancel=None,library=None):
    cfg=recipe(**cfg);check(cancel);events=arrange(cfg);base=Path(library or LIBRARY);base.mkdir(parents=True,exist_ok=True)
    dest=base/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+cfg['genre'].replace(' ','_')+'_'+str(cfg['bpm'])+'bpm')
    tmp=Path(tempfile.mkdtemp(prefix='.render-',dir=base));rng=random.Random(cfg['seed']^98765);factor=60/cfg['bpm']/PPQ;total=round(cfg['bars']*1920*factor*RATE);mix=array('f',[0])*total
    try:
        midi(tmp/'beat.mid',cfg,events,PARTS)
        for part in PARTS:
            check(cancel);midi(tmp/(part+'.mid'),cfg,events,[part]);fl_script(tmp/('JARVIS_'+part+'.pyscript'),part,events);buf=array('f',[0])*total;cache={}
            for at,n,d,v in events[part]:
                check(cancel);start=round(at*factor*RATE);dur=min(d*factor,.48 if part=='kick' else .26 if part=='snare' else .105 if part=='hihat' else 99)
                k=(n,dur);s=cache.get(k)
                if s is None:s=synth(part,n,dur,rng);cache[k]=s
                scale=v/127
                for i in range(min(len(s),total-start)):buf[start+i]+=s[i]*scale
            # Fixed stem gain preserves relative balance and prevents stem clipping.
            peak=max(map(abs,buf),default=1);gain=min(.7,.95/max(peak,1e-8));wav(tmp/(part+'.wav'),buf,gain)
            for i,x in enumerate(buf):mix[i]+=x*gain
        check(cancel);peak=max(map(abs,mix),default=1);wav(tmp/'mix.wav',mix,min(1,.95/max(peak,1e-8)))
        (tmp/'recipe.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8');(tmp/'README.txt').write_text('Original procedural beat. Set FL Studio tempo to '+str(cfg['bpm'])+' BPM. Import beat.mid into a NEW project, or place the six WAV stems at the same Playlist start. Individual MID files are editable notes. mix.wav is a preview, not an additional stem. Assign desired instruments and drum samples. Lower all stem faders together if needed to avoid clipping. Optional .pyscript files for supported FL Studio versions: copy into the user Piano roll scripts directory; select the script for an empty instrument Piano Roll. No existing notes are removed. Set drum sample root/pitch as needed.\n',encoding='utf-8');check(cancel);tmp.rename(dest);return dest
    except BaseException:shutil.rmtree(tmp,ignore_errors=True);raise

def generate_v2(cfg,cancel=None,library=None,events=None):
    check(cancel);events=arrange(cfg) if events is None else events;base=Path(library or LIBRARY);base.mkdir(parents=True,exist_ok=True)
    dest=base/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+cfg['genre'].replace(' ','_')+'_'+str(cfg['bpm'])+'bpm')
    tmp=Path(tempfile.mkdtemp(prefix='.render-',dir=base));factor=60/cfg['bpm']/PPQ;total=round(cfg['bars']*1920*factor*RATE);mix=array('f',[0])*total
    gains={'kick':.76,'snare':.51,'hihat':.27,'bass':.53,'chords':.23,'melody':.38}
    try:
        chosen=sound.select(cfg);check(cancel);sound.export_samples(tmp,chosen)
        midi(tmp/'beat.mid',cfg,events,PARTS);stems={}
        for part in PARTS:
            check(cancel);midi(tmp/(part+'.mid'),cfg,events,[part]);fl_script(tmp/('JARVIS_'+part+'.pyscript'),part,events)
            buf=array('f',[0])*total;cache={};audio=chosen[part][1]
            for at,n,d,v in events[part]:
                check(cancel);start=round(at*factor*RATE);k=(n,d) if part not in sound.DRUMS else ('drum',)
                if k not in cache:cache[k]=sound.render_note(part,n,d*factor,audio)
                sample=cache[k];scale=v/127*gains[part];limit=min(len(sample),total-start)
                if part in sound.DRUMS:limit=min(limit,int(RATE*1.5))
                # Small fade for a sample truncated at the clip boundary.
                fade=min(limit,220) if limit<len(sample) else 0
                for i in range(limit):buf[start+i]+=sample[i]*scale*(min(1,(limit-i)/fade) if fade else 1)
            stems[part]=buf
            for i,x in enumerate(buf):mix[i]+=x
        check(cancel);peak=max(max(map(abs,mix),default=0),*(max(map(abs,a),default=0) for a in stems.values()));gain=min(1,.92/max(peak,1e-8))
        for part,buf in stems.items():check(cancel);wav(tmp/(part+'.wav'),buf,gain)
        wav(tmp/'mix.wav',mix,gain)
        (tmp/'events.json').write_text(json.dumps(events),encoding='utf-8')
        (tmp/'recipe.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
        (tmp/'README.txt').write_text('JARVIS SOUND ENGINE 2.0. BPM: '+str(cfg['bpm'])+'; seed: '+str(cfg['seed'])+'. Set tempo in FL Studio and import the six WAV stems at the same Playlist position OR use mix.wav alone. MIDI and note-only .pyscript files remain editable. The samples folder contains the six exact source sounds used for this beat; load them into FL Studio Sampler and assign corresponding MIDI. Tonal sample roots: bass MIDI 36 (C2 scientific notation), chords MIDI 60 (C4), melody MIDI 72 (C5); FL octave labels may differ. sounds.json records names, origins and hashes. Imported stereo sounds are converted to mono. A fixed seed reproduces the composition; exact sounds require unchanged sample bank. Do not mix the six stems and mix.wav together.\n',encoding='utf-8')
        check(cancel);tmp.rename(dest);return dest
    except BaseException:shutil.rmtree(tmp,ignore_errors=True);raise

def library():
    if not LIBRARY.exists():return []
    return [p for p in sorted(LIBRARY.iterdir(),reverse=True) if p.is_dir() and not p.is_symlink() and (p/'recipe.json').is_file() and (p/'mix.wav').is_file()][:100]

def saved_events(folder,cfg):
    p=Path(folder)/'events.json'
    if not p.is_file():return arrange(cfg)
    data=json.loads(p.read_text(encoding='utf-8'));end=cfg['bars']*1920
    if set(data)!=set(PARTS):raise ValueError('Invalid saved notes')
    for part in PARTS:
        for at,n,d,v in data[part]:
            if not all(type(x) is int for x in (at,n,d,v)) or not (0<=at<end and 0<=n<=127 and 0<d<=end-at and 1<=v<=127):raise ValueError('Invalid saved note')
    return {part:[tuple(note) for note in data[part]] for part in PARTS}

def install_fl_scripts(beat_path,folder):
    """Regenerate trusted note-only scripts into an explicitly chosen FL user folder."""
    p=Path(beat_path).resolve(strict=True);base=LIBRARY.resolve();target=Path(folder).resolve(strict=True)
    if p.parent!=base or not p.is_dir() or p not in [x.resolve() for x in library()]:raise ValueError('Выбери бит из библиотеки JARVIS.')
    if not target.is_dir() or target.name.casefold()!='piano roll scripts':raise ValueError('Выбери пользовательскую папку Piano roll scripts из FL Studio Settings.')
    cfg=load_recipe(p/'recipe.json');events=saved_events(p,cfg)
    name='JARVIS_'+p.name
    if not re.fullmatch(r'JARVIS_[A-Za-z0-9_]+',name):raise ValueError('Необычное имя папки бита.')
    dest=target/name
    if dest.exists():raise ValueError('Скрипты этого бита уже существуют; ничего не перезаписано.')
    tmp=Path(tempfile.mkdtemp(prefix='.jarvis-',dir=target))
    try:
        for part in PARTS:fl_script(tmp/('JARVIS_'+part+'.pyscript'),part,events)
        tmp.rename(dest);return dest
    except BaseException:shutil.rmtree(tmp,ignore_errors=True);raise

def fl_path():
    if os.name!='nt':return None
    import mark4_services as m
    configured=m.get_setting('fl_exe','')
    if configured:
        p=Path(configured)
        if p.is_file() and p.name.lower() in ('fl64.exe','fl.exe'):return p
    for base in (os.environ.get('ProgramFiles'),os.environ.get('ProgramFiles(x86)')):
        if base:
            found=sorted((Path(base)/'Image-Line').glob('FL Studio*/FL64.exe'),reverse=True)
            if found:return found[0]
    return None

def launch_fl():
    exe=fl_path()
    if not exe:raise ValueError('FL Studio не найден. Укажи FL64.exe в Beat Studio.')
    subprocess.Popen([str(exe)],cwd=str(exe.parent),shell=False);return 'FL Studio: запуск запрошен. Импортируй MIDI в новый проект или WAV-дорожки в Playlist.'

def voice_recipe(t):
    # Explicit command, bounded fields; no executable content.
    # Accept a small, deterministic Russian spoken-number vocabulary.
    tens={'шестьдесят':60,'семьдесят':70,'восемьдесят':80,'девяносто':90,'десять':10,'двадцать':20,'тридцать':30,'сорок':40,'пятьдесят':50}
    for word,num in tens.items():
        t=t.replace('сто '+word+' бпм',str(100+num)+' бпм').replace(word+' бпм',str(num)+' бпм')
    t=t.replace('сто бпм','100 бпм').replace('четыре такта','4 такта').replace('восемь тактов','8 тактов').replace('шестнадцать тактов','16 тактов')
    mood='auto'
    moods={'мрачный':'dark','мелодичный':'melodic','агрессивный':'aggressive','спокойный':'chill'}
    for word,value in moods.items():
        if t.endswith(' '+word):t=t[:-len(word)-1];mood=value;break
        if 'бит '+word+' ' in t:t=t.replace('бит '+word+' ','бит ',1);mood=value;break
    match=re.fullmatch(r'(?:создай|напиши|сделай) (?:мне )?бит(?: (?:в стиле )?(trap|drill|boom bap|lofi|house|phonk|трэп|трап|дрилл|фонк|хаус|лоуфай|бум бэп))?(?: (?:на )?(\d{2,3})\s*(?:bpm|бпм))?(?: (4|8|16) такт(?:а|ов)?)?',t)
    if not match:return None
    aliases={'трэп':'trap','трап':'trap','дрилл':'drill','фонк':'phonk','хаус':'house','лоуфай':'lofi','бум бэп':'boom bap'};g=match[1] or 'trap';return recipe(aliases.get(g,g),match[2],bars=match[3] or 8,mood=mood)
