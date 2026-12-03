"""Install the cumulative Dota R4 patch into a chosen existing Jarvis project."""
from pathlib import Path
from datetime import datetime
import shutil
import sys

FILES = ('dota_control.py', 'dota_vision.py', 'dota_desktop.py',
         'dota_commands.py', 'command_router.py', 'dota/heroes.json',
         'dota/role_checkbox_off.png', 'dota/role_checkbox_on.png',
         'Setup_Dota.bat', 'requirements-dota.txt', 'dota_check.py',
         'Start_Dota_R4.bat')

def install(target, payload):
    target, payload = Path(target).resolve(), Path(payload).resolve()
    if not all((target / name).is_file() for name in ('jarvis.py', 'Start.bat', '.venv/Scripts/python.exe')):
        raise ValueError('Choose the existing Jarvis folder containing jarvis.py, Start.bat and .venv.')
    if not all((payload / name).is_file() for name in FILES):
        raise ValueError('Update archive is incomplete. Extract all files before running the installer.')
    for name in FILES:
        if name.endswith('.py'):
            compile((payload / name).read_bytes(), name, 'exec')
    backup = target / ('backup_dota_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    backup.mkdir()
    existing = []
    installed = []
    for name in FILES:
        dst = target / name
        if dst.is_file():
            previous = backup / name
            previous.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, previous)
            existing.append(name)
    try:
        for name in FILES:
            src, dst = payload / name, target / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + '.r4tmp')
            try:
                shutil.copyfile(src, tmp)
                if tmp.read_bytes() != src.read_bytes():
                    raise IOError('Copy verification failed: ' + name)
                tmp.replace(dst)
                installed.append(name)
            finally:
                tmp.unlink(missing_ok=True)
        for name in FILES:
            if (target/name).read_bytes() != (payload/name).read_bytes():
                raise IOError('Installed file verification failed: ' + name)
    except Exception:
        for name in reversed(installed):
            dst = target / name
            if name in existing:
                shutil.copyfile(backup/name, dst)
            else:
                dst.unlink(missing_ok=True)
        raise
    return backup

if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError('The installer needs the Jarvis project folder.')
        target = Path(sys.argv[1]).resolve()
        backup = install(target, Path(__file__).resolve().parent / 'payload')
        print('DOTA R4 INSTALLED OK')
        print('Project:', target)
        print('Backup:', backup)
        print('Start:', target / 'Start_Dota_R4.bat')
    except Exception as exc:
        print('UPDATE FAILED:', exc, file=sys.stderr)
        sys.exit(1)
