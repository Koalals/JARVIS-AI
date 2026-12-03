"""Legacy entrypoint: ACE-Step only. Existing DawVert remains untouched."""
import argparse
from pathlib import Path
import ace_only
def main():
    a=argparse.ArgumentParser();a.add_argument('--project',required=True,type=Path);a.add_argument('--start-ace',action='store_true');x=a.parse_args()
    if x.project.resolve()!=ace_only.ROOT:raise ValueError('Wrong JARVIS folder')
    if x.start_ace:ace_only.ensure_server();print(ace_only.status())
    else:ace_only.install()
if __name__=='__main__':
    try:main()
    except Exception as e:print('SETUP ERROR:',e);raise SystemExit(1)
