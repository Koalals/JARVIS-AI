from pathlib import Path
import sys,os
ROOT=Path(__file__).resolve().parent
site=ROOT/'.ultron_venv'/('Lib/site-packages' if os.name=='nt' else ('lib/python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor)+'/site-packages'))
if site.is_dir():sys.path.append(str(site))
import jarvis
from ultron_core import apply as ultron_apply
from mark2_core import apply as mark2_apply
ultron_apply(jarvis);mark2_apply(jarvis)
from voice_live import apply as live_voice_apply
live_voice_apply(jarvis);jarvis.main()
