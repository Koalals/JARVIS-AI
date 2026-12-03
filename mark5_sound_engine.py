"""Offline sound library and varied composition engine for MARK V. Stdlib only."""
from pathlib import Path
from array import array
import hashlib, random, math, wave, sys, os, re, json, shutil

ROOT=Path(__file__).resolve().parent
BANK=ROOT/'jarvis_sound_engine_bank'
USER_BANK=ROOT/'jarvis_samples'
RATE=44100
PARTS=('kick','snare','hihat','bass','chords','melody')
DRUMS=PARTS[:3]
ROOT_NOTES={'bass':36,'chords':60,'melody':72}
MOODS=('auto','dark','melodic','aggressive','chill')
KITS=('auto','builtin','user')
# Major / natural minor / harmonic minor / dorian / phrygian.
SCALES={'major':(0,2,4,5,7,9,11),'minor':(0,2,3,5,7,8,10),'harmonic':(0,2,3,5,7,8,11),'dorian':(0,2,3,5,7,9,10),'phrygian':(0,1,3,5,7,8,10)}
PROGRESSIONS={
 'minor':[(0,5,2,6),(0,3,5,4),(0,6,5,6),(0,5,3,4),(0,2,6,3),(0,3,6,5)],
 'major':[(0,4,5,3),(0,5,3,4),(0,1,3,4),(5,3,0,4),(0,3,1,4)],
 'harmonic':[(0,5,3,4),(0,3,1,4),(0,5,0,4),(0,2,5,4)],
 'phrygian':[(0,1,5,1),(0,5,6,1),(0,3,1,4),(0,1,6,5)],
 'dorian':[(0,3,6,3),(0,1,3,4),(0,6,3,4),(0,3,1,6)]}
KICKS={'trap':[(0,6,10,14),(0,3,7,11,14),(0,5,10,13),(0,7,9,14)],'drill':[(0,3,10,13),(0,5,7,11,15),(0,2,6,11,14),(0,3,8,11,13),(0,6,10,15)],'boom bap':[(0,7,10),(0,3,8,11),(0,6,9,14),(0,2,10,15)],'lofi':[(0,6,10),(0,7,11),(0,3,9),(0,5,10,14)],'house':[(0,4,8,12)],'phonk':[(0,4,7,10,12),(0,3,6,8,12,15),(0,4,8,11,14),(0,2,6,10,12)]}
MELODY_RHYTHMS=[(0,4,7,12),(0,3,6,10,14),(2,5,9,12,15),(0,6,11),(0,2,4,9,13),(0,7,10,14),(1,4,8,10,15),(0,8,12)]


def arrange(cfg,keys):
    r=random.Random(cfg['seed']^0x694DF);g=cfg['genre'];mood=cfg.get('mood','auto');root=keys[cfg['key']];bars=cfg['bars'];end=bars*1920
    if mood=='auto':mood=r.choice({'trap':['dark','aggressive','melodic'],'drill':['dark','aggressive','melodic'],'phonk':['dark','aggressive'],'lofi':['chill','melodic'],'house':['melodic','chill','aggressive'],'boom bap':['chill','dark','melodic']}[g])
    mode=r.choice({'dark':['minor','harmonic','phrygian'],'aggressive':['minor','phrygian','harmonic'],'melodic':['minor','major','dorian'],'chill':['major','dorian','minor']}[mood]);scale=SCALES[mode]
    prog=r.choice(PROGRESSIONS[mode]);prog2=prog if r.random()<.45 else r.choice(PROGRESSIONS[mode]);kickmotif=[r.choice(KICKS[g]),r.choice(KICKS[g])];rhythm=r.choice(MELODY_RHYTHMS);rhythm2=r.choice(MELODY_RHYTHMS)
    motif=[r.choice((0,2,4,7,9,11)) for _ in range(8)];octave=r.choice((0,0,12));hatstep=r.choice((1,2)) if g in ('drill','trap','phonk') else r.choice((2,2,4));events={p:[] for p in PARTS}
    def degree(d):return scale[d%7]+12*(d//7)
    def step(b,s):return b*1920+s*120+(round(120*cfg['swing']/100) if s%2 else 0)
    def add(part,at,n,d,v,jitter=0):
        at=max(0,min(end-1,int(at)+(r.randint(-jitter,jitter) if jitter else 0)));d=min(max(1,int(d)),end-at)
        events[part].append((at,int(n),d,max(1,min(127,int(v)))))
    for b in range(bars):
        base=b*1920;d=(prog2 if (b//4)%2 else prog)[b%4];croot=60+root;low=24+root+degree(d);chordnotes=[croot+degree(d+j) for j in (0,2,4)];breakbar=b>0 and b%8==7 and r.random()<.6;fill=b%4==3
        kicks=list(kickmotif[b%2]);
        if g!='house' and (b%2 or r.random()<.35):
            if r.random()<.5 and len(kicks)>3:kicks.pop(r.randrange(1,len(kicks)))
            if r.random()<.8:kicks.append(r.choice((2,3,5,7,9,11,13,15)))
        kicks=sorted(set(kicks));kicks=[s for s in kicks if not breakbar or s<10]
        sn=[8] if g in ('trap','drill') else [4,12]
        for s in kicks:add('kick',step(b,s),36,105,r.randint(101,123))
        for s in sn:add('snare',step(b,s),38,130,r.randint(100,119),3)
        if fill and r.random()<.8:add('snare',step(b,15),38,60,r.randint(43,75),3)
        if mood in ('aggressive','dark') and r.random()<.35:add('snare',step(b,r.choice((3,6,11,14))),38,60,r.randint(35,59),5)
        hatlist=range(0,16,hatstep)
        for s in hatlist:
            if (breakbar and s>11) or (s%4 and r.random()<(.18 if mood=='chill' else .08)):continue
            add('hihat',step(b,s),42,55,r.randint(75,105) if s%4==0 else r.randint(38,80),5)
        if g in ('trap','drill','phonk') and (fill or r.random()<.42):
            for k in range(1,r.choice((3,4,5))):add('hihat',base+1440+k*60,42,38,r.randint(40,84),2)
        # Bass follows rhythm, with occasional scale-tone approach and octave changes.
        for i,s in enumerate(kicks):
            n=low
            if i and r.random()<.22:n+=r.choice((0,12,degree(d+4)-degree(d)))
            if fill and i==len(kicks)-1 and r.random()<.6:n=24+root+degree((prog2 if (b//4)%2 else prog)[(b+1)%4])+r.choice((0,12))
            at=step(b,s);next_at=step(b,kicks[i+1]) if i+1<len(kicks) else base+1920;length=max(60,next_at-at-r.choice((18,35,65,110)))
            if mood=='chill' and i%2:length=max(60,int(length*.72))
            add('bass',at,n,length,r.randint(76,108))
        # Inversions, seventh chords and different chord rhythms.
        if r.random()<.32:chordnotes.append(croot+degree(d+6))
        if r.random()<.40:chordnotes[0]+=12
        voicing=sorted(chordnotes);positions=([0,8] if g=='house' else [0,10] if mood=='aggressive' and r.random()<.55 else [0])
        if not (breakbar and r.random()<.35):
            for i,s in enumerate(positions):
                dur=(positions[i+1]-s)*120-45 if i+1<len(positions) else (16-s)*120-r.randint(60,180)
                for n in voicing:add('chords',step(b,s),n,dur,r.randint(43,63),2)
        rr=rhythm2 if (b%4==3 or (b//4)%2 and b%2) else rhythm
        for i,s in enumerate(rr):
            if (breakbar and s>10) or (i>0 and r.random()<.09):continue
            nd=d+motif[i%len(motif)];nd+=r.choice((-1,1,2)) if fill and i>=len(rr)-2 else 0
            n=croot+degree(nd)+octave
            while n>91:n-=12
            while n<60:n+=12
            next_s=rr[i+1] if i+1<len(rr) else 16;length=min((next_s-s)*120-12,r.choice((130,205,290,410,580)));add('melody',step(b,s),n,length,r.randint(61,99),5)
    # Avoid overlapping repeated MIDI pitches; leave timing and velocities intact.
    for part in PARTS:
        out=[];last={}
        for at,n,d,v in sorted(events[part]):
            if n in last:
                idx=last[n];a,p,l,vel=out[idx]
                if a==at:continue
                if a+l>at:out[idx]=(a,p,at-a,vel)
            last[n]=len(out);out.append((at,n,d,v))
        events[part]=out
    return events


def read_wav(path):
    """Read bounded uncompressed mono/stereo PCM WAV and resample to 44.1 kHz."""
    with wave.open(str(path),'rb') as w:
        channels,width,rate,n=w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes()
        if channels not in (1,2) or width not in (1,2,3,4) or not 8000<=rate<=192000 or not 16<=n<=rate*8 or w.getcomptype()!='NONE':raise ValueError('Only PCM mono/stereo WAV up to 8 seconds')
        raw=w.readframes(n)
    if len(raw)!=n*channels*width:raise ValueError('Truncated WAV')
    if width==2:
        a=array('h');a.frombytes(raw)
        if sys.byteorder!='little':a.byteswap()
        vals=array('f',(x/32768 for x in a))
    elif width==1:vals=array('f',((x-128)/128 for x in raw))
    else:vals=array('f',(int.from_bytes(raw[i:i+width],'little',signed=True)/(1<<(width*8-1)) for i in range(0,len(raw),width)))
    if channels==2:vals=array('f',((vals[i]+vals[i+1])*.5 for i in range(0,len(vals),2)))
    if rate!=RATE:
        step=rate/RATE;out=array('f');N=len(vals)
        for i in range(max(1,round(N/step))):
            pos=min(N-1,i*step);j=int(pos);f=pos-j;out.append(vals[j]*(1-f)+vals[min(N-1,j+1)]*f)
        vals=out
    if max(map(abs,vals),default=0)<.0001:raise ValueError('Silent sample')
    return vals


def write_wav(path,values):
    pcm=array('h',(max(-32767,min(32767,round(x*32767))) for x in values))
    if sys.byteorder!='little':pcm.byteswap()
    with wave.open(str(path),'wb') as w:w.setparams((1,2,RATE,len(pcm),'NONE','not compressed'));w.writeframes(pcm.tobytes())


def pool(part,base):
    path=base/part
    return sorted(p for p in path.glob('*.wav') if p.is_file() and not p.is_symlink() and p.stat().st_size<=16*1024*1024)


def counts():
    return {p:{'builtin':len(pool(p,BANK)),'user':len(pool(p,USER_BANK)) if p in DRUMS else 0} for p in PARTS}


def classify(path):
    t=' '.join(path.parts).lower();t=re.sub(r'[^a-z0-9]+',' ',t)
    if re.search(r'\b(kicks?|bd|kickdrums?)\b',t):return 'kick'
    if re.search(r'\b(snares?|claps?|rims?|sd|rimshots?)\b',t):return 'snare'
    if re.search(r'\b(hi hats?|hihats?|hats?|hh|chh|ohh|shakers?|rides?)\b',t):return 'hihat'
    return None


def import_kit(folder,cancel=None,category='auto'):
    """Copy only explicitly selected local PCM drum sounds; no execution or deletion."""
    if category not in ('auto',)+DRUMS:raise ValueError('Unknown sample category')
    folder=Path(folder).resolve(strict=True)
    if not folder.is_dir():raise ValueError('Select a folder')
    if folder==USER_BANK.resolve() or USER_BANK.resolve() in folder.parents or folder in USER_BANK.resolve().parents:raise ValueError('Select an external drum kit folder')
    added=skipped=examined=0;limit=256
    for root,dirs,files in os.walk(folder,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not (Path(root)/d).is_symlink())
        for name in sorted(files):
            if cancel is not None and cancel.is_set():return f'Импорт остановлен. Добавлено: {added}, пропущено: {skipped}.'
            if examined>=1024 or added>=limit:return f'Лимит импорта: добавлено {added}, пропущено {skipped}. Повтори при необходимости.'
            path=Path(root)/name
            if path.suffix.lower()!='.wav' or path.is_symlink():continue
            examined+=1;part=classify(path.relative_to(folder)) if category=='auto' else category
            if part is None:skipped+=1;continue
            try:
                if path.stat().st_size>16*1024*1024:raise ValueError('Too large')
                values=read_wav(path);raw=path.read_bytes();sha=hashlib.sha256(raw).hexdigest();dest=USER_BANK/part;dest.mkdir(parents=True,exist_ok=True)
                if any(dest.glob(sha+'*.wav')):skipped+=1;continue
                name=re.sub(r'[^a-zA-Z0-9_-]+','_',path.stem)[:40] or part;dst=dest/(sha+'_'+name+'.wav');tmp=dst.with_suffix('.tmp')
                try:write_wav(tmp,values);os.replace(tmp,dst)
                finally:tmp.unlink(missing_ok=True)
                added+=1
            except (OSError,ValueError,wave.Error,EOFError):skipped+=1
    return f'Импорт Drum Kit: добавлено {added}, пропущено {skipped}. Неизвестные названия, дубли и несовместимые WAV пропускаются.'


def select(cfg):
    r=random.Random(cfg['seed']^0xFD782);result={};kit=cfg.get('kit','auto');genre=cfg['genre'];mood=cfg['mood']
    prefer={'drill':('deep','808','drill','metallic','dark','bell','reese','chime'),'trap':('808','clap','closed','bell','glass','keys'),'phonk':('distorted','hard','industrial','metallic','dirty','cow','lead'),'boom bap':('tight','dusty','rim','closed','keys','wood'),'lofi':('round','dusty','shaker','soft','warm','dream'),'house':('punch','clap','open','pad','analog','saw')}[genre]
    for part in PARTS:
        builtin=pool(part,BANK);user=pool(part,USER_BANK) if part in DRUMS else []
        if kit=='user' and user:choices=user
        elif kit=='auto' and user and r.random()<.6:choices=user
        else:choices=builtin
        if not choices:raise ValueError('Sound bank missing: '+part+'; reinstall SOUND ENGINE')
        weights=[3 if any(x in p.stem.lower() for x in prefer) else 1 for p in choices]
        # Skip unusable imported samples rather than break beat rendering.
        while choices:
            p=r.choices(choices,weights=weights,k=1)[0]
            try:audio=read_wav(p);break
            except (OSError,ValueError,wave.Error,EOFError):i=choices.index(p);choices.pop(i);weights.pop(i)
        else:raise ValueError('No valid samples for '+part)
        result[part]=(p,audio)
    return result


def render_note(part,n,dur,audio):
    if part in DRUMS:
        # One-shots use their actual decay rather than the short MIDI trigger length.
        return audio
    N=max(1,int(dur*RATE));step=2**((n-ROOT_NOTES[part])/12);out=array('f');L=len(audio);attack=max(1,int(.003*RATE));release=max(1,min(N//2,int(.045*RATE)))
    for i in range(N):
        pos=i*step;j=int(pos)
        if j>=L-1:break
        frac=pos-j;env=min(1,i/attack,(N-i)/release);out.append((audio[j]*(1-frac)+audio[j+1]*frac)*env)
    if len(out)<N and out:
        fade=min(len(out),release)
        for i in range(fade):out[len(out)-fade+i]*=(fade-i)/fade
    return out


def export_samples(directory,chosen):
    samples=directory/'samples';samples.mkdir();result={}
    for part,(path,audio) in chosen.items():
        dest=samples/(part+'.wav');write_wav(dest,audio);result[part]={'name':path.stem,'source':'builtin' if BANK in path.parents else 'user','file':'samples/'+dest.name,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'root_midi':ROOT_NOTES.get(part)}
    (directory/'sounds.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
