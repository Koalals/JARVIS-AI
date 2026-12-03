"""Reversible installer. Downloads models before changing existing source."""
from __future__ import annotations
import argparse, ast, hashlib, json, os, shutil, subprocess, sys, tempfile, time, urllib.request, http.client
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent
NAMES=('mark2_start.py','speech_input.py','voice_live.py','live_voice_worker.py')
HOOK='    # JARVIS_LIVE_PLUS_1\n'
START='ultron_apply(jarvis);mark2_apply(jarvis);jarvis.main()'
NEW_START='ultron_apply(jarvis);mark2_apply(jarvis)\nfrom voice_live import apply as live_voice_apply\nlive_voice_apply(jarvis);jarvis.main()'
MODEL='qwen3:4b-instruct'
PIN='49a0d23f04e055f1766e5ad15ea2d121a90fa17a'
VOICE_BASE='https://huggingface.co/rhasspy/piper-voices/resolve/'+PIN+'/ru/ru_RU/ruslan/medium/'
VOICE_FILES={'ru_RU-ruslan-medium.onnx':('731eb188e63b4c57320e38047ba2d850',63201294),'ru_RU-ruslan-medium.onnx.json':('b5b2edc5be5ce94e32ccb5239d18c012',7007),'MODEL_CARD':('7b50a255192cc1c44358d7cb20ddbb5c',313)}

def sha(b):return hashlib.sha256(b).hexdigest() if b is not None else None

def read(p):
    if p.is_symlink():raise ValueError('Refuse symlink: '+str(p))
    return p.read_bytes() if p.exists() else None

def atomic(p,b):
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.liveplus-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:Path(tmp).unlink(missing_ok=True)

def encode(s,orig):
    if b'\r\n' in orig:s=s.replace('\n','\r\n')
    return s.encode('utf-8-sig' if orig.startswith(b'\xef\xbb\xbf') else 'utf-8')

def patch_capture(orig):
    s=orig.decode('utf-8-sig').replace('\r\n','\n')
    if HOOK in s:return orig
    if '# JARVIS_LIVE_CONVERSATION_1' not in s:raise ValueError('Existing Live Conversation wake/stop patch required')
    node=next((x for x in ast.parse(s).body if isinstance(x,ast.FunctionDef) and x.name=='capture_command'),None)
    if not node:raise ValueError('capture_command not found')
    lines=s.splitlines(keepends=True);body=''.join(lines[node.lineno-1:node.end_lineno]);anchor='                return raw, command\n'
    if body.count(anchor)!=1 or 'tail = AudioTail(rate)' not in body or 'armed = deadline is not None' not in body:raise ValueError('Unknown capture layout; no changes')
    addition=('                # JARVIS_LIVE_PLUS_1\n'
              '                from voice_live import refine as live_refine\n'
              '                command = live_refine(command, raw, details, tail, rate, armed, cancel, closed)\n'
              '                if cancel.is_set() or closed.is_set():\n'
              '                    return None\n')
    lines[node.lineno-1:node.end_lineno]=[body.replace(anchor,addition+anchor,1)];out=''.join(lines);compile(out,'speech_input.py','exec');return encode(out,orig)

def patch_start(orig):
    s=orig.decode('utf-8-sig').replace('\r\n','\n')
    if NEW_START in s:return orig
    if s.count(START)!=1:raise ValueError('Unknown mark2_start.py; no changes')
    out=s.replace(START,NEW_START,1);compile(out,'mark2_start.py','exec');return encode(out,orig)

def plan(root):
    for name in ('jarvis.py','speech_input.py','mark2_start.py','ultron_core.py','ultron_audio.py','mark2_core.py','jarvis_ai.py','Start_AI_Local.bat','music_unified_ui.py','ace_only.py'):
        if not (root/name).is_file():raise ValueError('MARK V / ACE ONLY required; missing '+name)
    if 'mark2_start.py' not in (root/'Start_AI_Local.bat').read_text(encoding='utf-8-sig'):raise ValueError('MARK II+ startup is not active')
    if '_live_active' not in (root/'jarvis.py').read_text(encoding='utf-8-sig'):raise ValueError('Live Conversation not present in jarvis.py')
    for name,anchors in {'mark2_core.py':['def selected_request(', 'self.dialogue.request=lambda'], 'ultron_core.py':['def loopback(', 'class StreamSpeech', 'def settings('], 'ultron_audio.py':['def voice(', 'voice().synthesize']}.items():
        s=(root/name).read_text(encoding='utf-8-sig')
        if not all(a in s for a in anchors):raise ValueError('Incompatible '+name)
    before={n:read(root/n) for n in NAMES};after={'mark2_start.py':patch_start(before['mark2_start.py']),'speech_input.py':patch_capture(before['speech_input.py'])}
    for n in NAMES[2:]:
        b=read(HERE/n);compile(b,n,'exec');after[n]=b
        if before[n] is not None and before[n]!=b:raise ValueError('Different existing '+n+'; no changes')
    return before,after

def python_path(root,env):return root/env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')

def ollama(path,payload=None,timeout=60):
    conn=http.client.HTTPConnection('127.0.0.1',11434,timeout=timeout)
    try:
        conn.request('GET' if payload is None else 'POST',path,None if payload is None else json.dumps(payload).encode('utf-8'),{'Content-Type':'application/json'})
        r=conn.getresponse()
        if r.status!=200:raise RuntimeError('Ollama HTTP '+str(r.status)+': '+r.read(1000).decode(errors='replace'))
        if path=='/api/pull':
            last=None;last_print=0
            while line:=r.readline(262144):
                row=json.loads(line);last=row
                if row.get('error'):raise RuntimeError(row['error'])
                if time.monotonic()-last_print>2 or row.get('status')=='success':
                    total=row.get('total',0);completed=row.get('completed',0)
                    print(row.get('status',''),str(round(completed/total*100))+'%' if total else '',flush=True);last_print=time.monotonic()
            if not last or last.get('status')!='success':raise RuntimeError('Model pull not completed')
            return last
        return json.loads(r.read(2_000_000))
    finally:conn.close()

def model_present():
    return any(x.get('name')==MODEL or x.get('model')==MODEL for x in ollama('/api/tags').get('models',[]))

def download(url,path,md5,size):
    def valid(p):
        if not p.is_file() or p.stat().st_size!=size:return False
        h=hashlib.md5()
        with p.open('rb') as f:
            for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
        return h.hexdigest()==md5
    if valid(path):return
    tmp=path.with_name(path.name+'.part');print('Downloading',path.name,flush=True)
    try:
        with urllib.request.urlopen(url,timeout=60) as src,tmp.open('wb') as dst:
            total=0
            while block:=src.read(1024*1024):
                total+=len(block)
                if total>size:raise ValueError('Unexpected download size')
                dst.write(block)
        if not valid(tmp):raise ValueError('Voice checksum mismatch: '+path.name)
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def setup(root):
    current=python_path(root,'.venv');worker=python_path(root,'.live_voice_venv')
    if not current.is_file():raise ValueError('Jarvis .venv missing')
    if not model_present():
        print('Downloading dialogue model (about 2.5 GB).',flush=True);ollama('/api/pull',{'model':MODEL,'stream':True},timeout=180)
    print('Checking Qwen dialogue model...',flush=True)
    response=ollama('/api/chat',{'model':MODEL,'messages':[{'role':'user','content':'Ответь одним словом: готов.'}],'stream':False,'think':False,'keep_alive':0,'options':{'num_ctx':2048,'num_predict':48}},timeout=180)
    if not response.get('message',{}).get('content','').strip():raise ValueError('Qwen did not produce text')
    print('QWEN LIVE READY',flush=True)
    if not worker.is_file():subprocess.run([str(current),'-m','venv',str(root/'.live_voice_venv')],check=True)
    subprocess.run([str(worker),'-m','pip','install','--only-binary=:all:','faster-whisper==1.2.1','numpy','scipy'],check=True)
    # Worker script needs to resolve model directory relative to the project. During setup use a temporary copy in the project.
    tmp=root/'_liveplus_setup_worker.py'
    if tmp.exists():raise ValueError('Temporary setup file already exists: '+tmp.name)
    try:
        atomic(tmp,(HERE/'live_voice_worker.py').read_bytes())
        env=os.environ.copy();env.update(PYTHONUTF8='1',HF_HUB_DISABLE_TELEMETRY='1',HF_HUB_DISABLE_IMPLICIT_TOKEN='1');env.pop('HF_HUB_OFFLINE',None)
        subprocess.run([str(worker),str(tmp),'setup'],check=True,cwd=root,env=env)
    finally:tmp.unlink(missing_ok=True)
    voices=root/'ultron_models';voices.mkdir(exist_ok=True)
    for name,(md5,size) in VOICE_FILES.items():download(VOICE_BASE+name,voices/('ruslan_MODEL_CARD.txt' if name=='MODEL_CARD' else name),md5,size)
    # Install missing TTS dependency into the actual interpreter used by Jarvis.
    probe=subprocess.run([str(current),'-c','from piper import PiperVoice'],cwd=root,capture_output=True)
    if probe.returncode:
        print('Installing missing Piper TTS into Jarvis environment...',flush=True)
        subprocess.run([str(current),'-m','pip','install','--only-binary=:all:','piper-tts>=1.3,<2'],check=True,cwd=root)
    code="import sys;from pathlib import Path;root=Path.cwd();sys.path.append(str(root/'.ultron_venv'/('Lib/site-packages' if sys.platform=='win32' else 'lib/python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor)+'/site-packages')));from piper import PiperVoice;v=PiperVoice.load(root/'ultron_models'/'ru_RU-ruslan-medium.onnx',use_cuda=False);assert any(c.audio_int16_bytes for c in v.synthesize('Джарвис на связи.'));print('RUSLAN VOICE READY')"
    subprocess.run([str(current),'-c',code],check=True,cwd=root)

def install(root,downloads=True):
    before,after=plan(root)
    if downloads:setup(root)
    changes={n:b for n,b in after.items() if b!=before[n]}
    if not changes:print('VOICE LIVE ALREADY INSTALLED');return
    backup=root/('backup_live_voice_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));backup.mkdir();info={}
    for n,b in changes.items():
        if before[n] is not None:atomic(backup/n,before[n])
        info[n]={'before':sha(before[n]),'after':sha(b)}
    atomic(backup/'manifest.json',json.dumps(info,indent=2).encode());done=[]
    try:
        for n,b in changes.items():
            if read(root/n)!=before[n]:raise ValueError('File changed during install: '+n)
            atomic(root/n,b);done.append(n)
    except BaseException:
        for n in reversed(done):
            if before[n] is None:(root/n).unlink(missing_ok=True)
            else:atomic(root/n,before[n])
        raise
    print('VOICE LIVE SUCCESS. Backup:',backup,flush=True)

def rollback(root):
    backups=sorted(root.glob('backup_live_voice_*'),reverse=True)
    if not backups:raise ValueError('No backup')
    backup=backups[0];info=json.loads((backup/'manifest.json').read_text());before={};after={}
    for n,h in info.items():
        if n not in NAMES:raise ValueError('Unknown backup entry')
        before[n]=read(backup/n) if h['before'] is not None else None;after[n]=read(root/n)
        if sha(before[n])!=h['before'] or sha(after[n])!=h['after']:raise ValueError('Changed files; rollback refused: '+n)
    done=[]
    try:
        for n,b in before.items():
            if b is None:(root/n).unlink()
            else:atomic(root/n,b)
            done.append(n)
    except BaseException:
        for n in done:atomic(root/n,after[n])
        raise
    print('VOICE LIVE ROLLBACK OK. Models and data kept.')

def diagnostic(root):
    plan(root);print('COMPATIBILITY OK')
    try:print('Qwen dialogue model:', 'READY' if model_present() else 'MISSING')
    except Exception as e:print('Ollama:',str(e))
    print('Whisper Small:', 'files present' if (root/'live_voice_models'/'whisper'/'model.bin').is_file() else 'missing')
    print('Ruslan:', 'files present' if (root/'ultron_models'/'ru_RU-ruslan-medium.onnx').is_file() else 'missing')
    print('Patch:', 'installed' if 'voice_live' in (root/'mark2_start.py').read_text(encoding='utf-8-sig') else 'not installed')
    print('Audio and generation tests require local hardware.')

def main():
    p=argparse.ArgumentParser();p.add_argument('--project',required=True,type=Path);g=p.add_mutually_exclusive_group();g.add_argument('--check',action='store_true');g.add_argument('--rollback',action='store_true');a=p.parse_args();root=a.project.resolve()
    try:
        if a.check:diagnostic(root)
        elif a.rollback:rollback(root)
        else:install(root)
    except Exception as e:print('VOICE LIVE ERROR:',e,flush=True);print('If install failed before SUCCESS, previous source is preserved; downloaded models may remain.',flush=True);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
