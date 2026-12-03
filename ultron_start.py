from pathlib import Path
import sys,os
ROOT=Path(__file__).resolve().parent
# Same Python version as the existing .venv; keep existing dependencies first.
site=ROOT/'.ultron_venv'/('Lib/site-packages' if os.name=='nt' else ('lib/python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor)+'/site-packages'))
if site.is_dir():sys.path.append(str(site))
import jarvis
from ultron_core import apply
apply(jarvis)
jarvis.main()
