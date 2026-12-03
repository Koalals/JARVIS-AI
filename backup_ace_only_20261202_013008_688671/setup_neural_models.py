"""Opt-in external installations into dedicated environments, never the main JARVIS venv."""
import argparse, os, shutil, subprocess, sys
from pathlib import Path

def run(args,cwd=None,env=None):
    print('>', ' '.join(map(str,args)),flush=True)
    subprocess.run(list(map(str,args)),cwd=cwd,env=env,check=True,shell=False)

def pyenv(path):
    exe=path/'Scripts'/'python.exe'
    if not exe.exists():
        py=shutil.which('py')
        if py:run([py,'-3.11','-m','venv',path])
        elif sys.version_info[:2]==(3,11):run([sys.executable,'-m','venv',path])
        else:raise RuntimeError('Install Python 3.11 x64 (with py launcher) from python.org first.')
    return exe

def clone(url,dest):
    if not dest.exists():run(['git','clone','--depth','1',url,dest])
    elif not (dest/'.git').is_dir():raise RuntimeError('Existing non-git folder: '+str(dest))
    run(['git','-C',dest,'rev-parse','HEAD'])

def main():
    a=argparse.ArgumentParser();a.add_argument('--project',required=True,type=Path);a.add_argument('--start-ace',action='store_true');args=a.parse_args();root=args.project.resolve();tools=root/'jarvis_neural_tools';tools.mkdir(exist_ok=True)
    if not (root/'mark5_neural.py').exists():raise RuntimeError('Install neural patch first.')
    if args.start_ace:
        uv=tools/'bootstrap'/'Scripts'/'uv.exe';repo=tools/'ACE-Step-1.5'
        if not uv.is_file() or not (repo/'pyproject.toml').is_file():raise RuntimeError('Install ACE-Step from the model menu first.')
        env=dict(os.environ,ACESTEP_API_HOST='127.0.0.1',ACESTEP_API_PORT='8001',ACESTEP_INIT_LLM='false',ACESTEP_CONFIG_PATH='acestep-v15-turbo',ACESTEP_NO_INIT='true',ACESTEP_USE_FLASH_ATTENTION='false',ACESTEP_OFFLOAD_TO_CPU='true')
        run([uv,'run','--no-sync','acestep-api'],repo,env);return
    print('1. FLP exporter (DawVert)\n2. ACE-Step music AI\n3. Demucs stem separator (CPU)\n4. MIDI-GPT melody model (license acceptance may be required)\n5. Install 1+2+3\n6. Install 1+2+3+4\n7. Status / exit')
    print('Downloads may be many GB. Git, Python 3.11 x64, Internet and disk space required. No administrator access needed. Review upstream licenses.')
    choice=input('Select: ').strip();options={'1':[1],'2':[2],'3':[3],'4':[4],'5':[1,2,3],'6':[1,2,3,4],'7':[]}.get(choice)
    if options is None:raise ValueError('Invalid choice')
    if not options:
        sys.path.insert(0,str(root));import mark5_neural as n;print(n.status());return
    if input('Download and install selected tools? [y/N]: ').lower()!='y':return
    if any(n in options for n in (1,2)) and not shutil.which('git'):raise RuntimeError('Install Git for Windows and restart this installer.')
    for opt in options:
        if opt==1:
            repo=tools/'DawVert';clone('https://github.com/DawVert/DawVert.git',repo);py=pyenv(tools/'dawvert_env');run([py,'-m','pip','install','-r',repo/'requirements.txt'],repo)
            # This tests CLI initialization only, not conversion.
            run([py,repo/'dawvert_cmd.py','-h'],repo)
            sys.path.insert(0,str(root));import mark5_neural as n
            import wave,math,struct
            demo=n.unique_folder(n.LIBRARY,'flp_test');demo.mkdir()
            # Short synthetic tracks for checking real converter on this PC.
            for i,name in enumerate(('mix','drums','bass','other','vocals')):
                with wave.open(str(demo/(name+'.wav')),'wb') as w:
                    w.setparams((1,2,44100,0,'NONE',''));w.writeframes(b''.join(struct.pack('<h',int(2000*math.sin(2*math.pi*(220+110*i)*j/44100))) for j in range(44100)))
            try:
                project=n.convert(demo,120);print('Real converter smoke test (header only):',project)
                print('Open this test project in FL Studio and confirm all 4 audio tracks play.')
            except Exception as e:print('FLP smoke test FAILED:',e);print('See conversion log in',demo);raise
        elif opt==2:
            repo=tools/'ACE-Step-1.5';clone('https://github.com/ACE-Step/ACE-Step-1.5.git',repo);py=pyenv(tools/'bootstrap');run([py,'-m','pip','install','uv']);uv=py.parent/'uv.exe';run([uv,'sync','--python','3.11'],repo)
            print('ACE-Step weights will download on first launch/generation. Use START_ACE.cmd.')
        elif opt==3:
            py=pyenv(tools/'demucs_env');run([py,'-m','pip','install','torch==2.5.1','torchaudio==2.5.1','--index-url','https://download.pytorch.org/whl/cpu']);run([py,'-m','pip','install','demucs==4.0.1']);run([py,'-m','demucs','--help'])
        elif opt==4:
            py=pyenv(tools/'midi_env');run([py,'-m','pip','install','midigpt[inference]','mido']);run([py,'-c','from midigpt.inference import InferenceEngine, GenerationRequest, InferenceConfig, TrackPrompt; print("MIDI-GPT import OK")']);print('If checkpoint access is gated, review its license and use hf auth login in this venv. See README.')
    print('Selected dependencies installed. Model downloads and inference are not validated yet.')
if __name__=='__main__':
    try:main()
    except Exception as e:print('SETUP ERROR:',e);raise SystemExit(1)
