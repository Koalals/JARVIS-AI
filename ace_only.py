"""One music generator. Dedicated ACE-Step runtime, no changes to JARVIS venv."""
from pathlib import Path
import os, sys, subprocess, shutil, socket, time, threading, tempfile, zipfile, urllib.request, json
import mark5_neural as neural
ROOT=neural.ROOT
TOOLS=neural.TOOLS
REPO=TOOLS/'ACE-Step-1.5'
LOG=TOOLS/'ace_server.log'
INSTALL_LOG=TOOLS/'ace_install.log'
LOCK=threading.Lock()
PROCESS=None

def gpu_profile():
    # Conservative headroom: don't equate installed VRAM with available VRAM.
    name='';mb=free=0
    try:
        raw=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,memory.free','--format=csv,noheader,nounits'],timeout=5,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stderr=subprocess.DEVNULL,text=True)
        name,total,available=raw.splitlines()[0].rsplit(',',2);mb=int(total.strip());free=int(available.strip());name=name.strip()
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):pass
    offload=not (mb>=12*1024 and free>=11500)
    offload_dit=not (mb>=8*1024 and free>=7600)
    if os.environ.get('JARVIS_ACE_SAFE')=='1':offload=offload_dit=True
    return {'model':'acestep-v15-turbo','name':name,'vram_mb':mb,'free_mb':free,'offload':offload,'offload_dit':offload_dit}

def executable():
    for name in ('python_embeded','python_embedded'):
        p=REPO/name/'python.exe'
        if p.is_file():return [str(p),'-m','acestep.api_server']
    p=REPO/'.venv'/'Scripts'/'acestep-api.exe'
    if p.is_file():return [str(p)]
    p=REPO/'.venv'/'Scripts'/'python.exe'
    if p.is_file() and (REPO/'acestep'/'api_server.py').is_file():return [str(p),'-m','acestep.api_server']
    return None

def environment():
    profile=gpu_profile();env=dict(os.environ)
    for k in ('ACESTEP_CONFIG_PATH2','ACESTEP_CONFIG_PATH3','ACESTEP_API_KEY','ACESTEP_LM_MODEL_PATH'):
        env.pop(k,None)
    env.update(ACESTEP_API_HOST='127.0.0.1',ACESTEP_API_PORT='8001',ACESTEP_CONFIG_PATH=profile['model'],ACESTEP_DEVICE='auto',ACESTEP_INIT_LLM='false',ACESTEP_NO_INIT='false',ACESTEP_USE_FLASH_ATTENTION='false',ACESTEP_OFFLOAD_TO_CPU=str(profile['offload']).lower(),ACESTEP_OFFLOAD_DIT_TO_CPU=str(profile['offload_dit']).lower(),PYTHONUTF8='1')
    return env

def installed():return executable() is not None

def status():
    p=gpu_profile();ready=neural.ace_ready();model='не определена'
    if ready:
        try:model=str(neural.unwrap(neural.api('/v1/models',timeout=3)).get('default_model','не определена'))
        except (OSError,ValueError,AttributeError):pass
    return '\n'.join(['ACE-Step 1.5: '+('API отвечает' if ready else 'установлен, сервер не запущен' if installed() else 'не установлен'), 'Модель сервера: '+model, 'При новом запуске: '+p['model']+' (8 шагов, 1 трек, LM отключен)', 'NVIDIA: '+(p['name']+' / '+str(p['free_mb'])+' из '+str(p['vram_mb'])+' MiB свободно' if p['vram_mb'] else 'не определена; возможен CPU или другая GPU'), 'Профиль следующего запуска: CPU offload '+str(p['offload'])+', DiT offload '+str(p['offload_dit']), 'FLP: '+('DawVert найден' if neural.python_for('dawvert_env').is_file() and (TOOLS/'DawVert'/'dawvert_cmd.py').is_file() else 'DawVert не установлен'), 'Журнал запуска: '+str(LOG)])

def diagnose():
    print(status(),flush=True)
    if not installed():return
    candidates=[REPO/n/'python.exe' for n in ('python_embeded','python_embedded')]+[REPO/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')]
    py=next((x for x in candidates if x.is_file()),None)
    if py:
        code="import torch; print('torch:',torch.__version__); print('CUDA build:',torch.version.cuda); print('HIP build:',getattr(torch.version,'hip',None)); print('CUDA available:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'not detected'); print('XPU available:',hasattr(torch,'xpu') and torch.xpu.is_available())"
        try:subprocess.run([str(py),'-c',code],cwd=str(REPO),timeout=120,check=True)
        except (OSError,subprocess.SubprocessError) as e:print('Torch probe failed:',e)
    if LOG.is_file():
        print('--- ACE server log (last 35 lines) ---')
        with LOG.open('rb') as f:f.seek(max(0,LOG.stat().st_size-48000));lines=f.read().decode('utf-8','replace').splitlines()
        print('\n'.join(lines[-35:]))

def ensure_server(cancel=None,timeout=1800):
    global PROCESS
    with LOCK:
        neural.check(cancel)
        if neural.ace_ready():return
        args=executable()
        if not args:raise ValueError('Установи ACE-Step кнопкой «Установить ИИ» или INSTALL_ACE_ONLY.cmd.')
        TOOLS.mkdir(parents=True,exist_ok=True)
        if PROCESS is None or PROCESS.poll() is not None:
            with socket.socket() as s:
                s.settimeout(.3)
                if s.connect_ex(('127.0.0.1',8001))==0:raise ValueError('Порт 8001 занят или ACE-Step ещё загружается. Проверь журнал '+str(LOG)+'. Не закрываю другие программы.')
            with LOG.open('ab') as out:
                out.write(('\n=== '+time.strftime('%Y-%m-%d %H:%M:%S')+' ===\n').encode());out.flush()
                PROCESS=subprocess.Popen(args,cwd=str(REPO),env=environment(),stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),shell=False)
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            neural.check(cancel)
            if neural.ace_ready():return
            if PROCESS.poll() is not None:raise ValueError('ACE-Step завершился с кодом '+str(PROCESS.returncode)+'. Журнал: '+str(LOG))
            if cancel is not None:cancel.wait(2)
            else:time.sleep(2)
        raise ValueError('ACE-Step не успел запуститься. Проверь загрузку весов/ошибки: '+str(LOG))

def run(args,cwd=None):
    args=list(map(str,args));print('>',subprocess.list2cmdline(args),flush=True)
    with INSTALL_LOG.open('ab') as log:
        log.write(('\n> '+subprocess.list2cmdline(args)+'\n').encode('utf-8'));log.flush()
        p=subprocess.Popen(args,cwd=str(cwd) if cwd else None,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,shell=False)
        for line in p.stdout:
            log.write(line);log.flush();print(line.decode('utf-8',errors='replace').rstrip(),flush=True)
        if p.wait():raise ValueError('Установка завершилась ошибкой. Журнал: '+str(INSTALL_LOG))

def fetch_repo():
    if REPO.exists():
        if not (REPO/'pyproject.toml').is_file():raise ValueError('Неполная папка ACE-Step: '+str(REPO)+'. Переименуй её и повтори установку.')
        return
    git=shutil.which('git')
    if git:
        with tempfile.TemporaryDirectory(dir=TOOLS) as temp:
            dest=Path(temp)/'source';run([git,'clone','--depth','1','https://github.com/ace-step/ACE-Step-1.5.git',dest]);dest.rename(REPO)
        return
    print('Git не найден: скачиваю официальный ZIP исходников ACE-Step.',flush=True)
    with tempfile.TemporaryDirectory(dir=TOOLS) as temp:
        temp=Path(temp);archive=temp/'source.zip'
        with urllib.request.urlopen('https://github.com/ace-step/ACE-Step-1.5/archive/refs/heads/main.zip',timeout=90) as r, archive.open('wb') as f:
            total=0
            while True:
                chunk=r.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>512*1024*1024:raise ValueError('Неожиданно большой архив исходников.')
                f.write(chunk)
        with zipfile.ZipFile(archive) as z:
            for i in z.infolist():
                dest=(temp/i.filename).resolve()
                if temp.resolve() not in dest.parents or i.filename.startswith('/') or '\\' in i.filename or ((i.external_attr>>16)&0o170000)==0o120000:raise ValueError('Небезопасный путь в архиве.')
            if sum(i.file_size for i in z.infolist())>2*1024**3:raise ValueError('Неожиданный размер распаковки.')
            z.extractall(temp)
        dirs=[p for p in temp.iterdir() if p.is_dir() and (p/'pyproject.toml').is_file()]
        if len(dirs)!=1:raise ValueError('Не найден pyproject.toml ACE-Step.')
        dirs[0].rename(REPO)

def install():
    if os.name!='nt':raise ValueError('Установка предназначена для Windows.')
    TOOLS.mkdir(exist_ok=True)
    if installed():print('Существующее окружение ACE-Step найдено. Проверяю запуск.',flush=True)
    else:
        if shutil.disk_usage(TOOLS).free<15*1024**3:raise ValueError('Недостаточно места: освободи минимум 15 ГБ; для весов может понадобиться больше.')
        fetch_repo()
        uv=TOOLS/'bootstrap'/'Scripts'/'uv.exe'
        if not uv.is_file():
            env=TOOLS/'ace_bootstrap';py=env/'Scripts'/'python.exe';uv=env/'Scripts'/'uv.exe'
            if not py.is_file():run([sys.executable,'-m','venv',env])
            if not uv.is_file():run([py,'-m','pip','install','uv'])
        run([uv,'sync','--python','3.11'],REPO)
        if not installed():raise ValueError('Не найден исполнитель ACE-Step после установки. '+str(INSTALL_LOG))
    print('Запуск ACE-Step. При первом запуске будут скачиваться веса. Журнал:',LOG,flush=True)
    ensure_server(timeout=3600)
    print('ACE API ONLINE. Это проверка API, не качества генерации.',flush=True)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--diagnose',action='store_true');p.add_argument('--install',action='store_true');p.add_argument('--start',action='store_true');p.add_argument('--remove-unused',action='store_true');a=p.parse_args()
    try:
        if a.diagnose:diagnose()
        elif a.install:install()
        elif a.start:ensure_server();print(status())
        elif a.remove_unused:
            print('Удалятся только отдельные окружения MIDI-GPT и Demucs, если они есть. Старые биты, FLP, ACE-Step и DawVert сохраняются.')
            if input('Для удаления введи DELETE: ').strip()=='DELETE':
                for name in ('midi_env','demucs_env'):
                    d=TOOLS/name
                    if d.is_dir() and not d.is_symlink() and (d/'pyvenv.cfg').is_file():shutil.rmtree(d);print('Removed:',d)
                    elif d.exists():print('Skip unrecognized folder:',d)
                print('Готово. Общий кэш моделей не тронут.')
            else:print('Отменено.')
        else:print(status())
    except Exception as e:print('ACE ONLY ERROR:',e,flush=True);raise SystemExit(1)
