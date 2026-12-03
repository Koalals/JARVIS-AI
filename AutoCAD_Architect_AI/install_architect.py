"""Install the existing ARCHITECT integration without replacing MARK II code."""
from datetime import datetime
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SKILL = Path(__file__).resolve().parent
ROOT = SKILL.parent
CONFIG = ROOT / 'mark2_settings.json'


def run(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=SKILL, check=True)


def main():
    required = ('mark2_services.py', 'mark2_start.py', 'Start_AI_Local.bat')
    if not all((ROOT / x).is_file() for x in required):
        raise RuntimeError('Place AutoCAD_Architect_AI directly inside the JARVIS MARK II folder.')
    source = (ROOT / 'mark2_services.py').read_text(encoding='utf-8-sig')
    if not all(x in source for x in ('def architect(', 'mark2_settings.json', 'scripts/generate_dxf.py', 'assets/A-001.json')):
        raise RuntimeError('ARCHITECT integration not recognized. No settings changed.')
    # Read settings first and refuse to discard an unreadable configuration.
    old = json.loads(CONFIG.read_text(encoding='utf-8-sig')) if CONFIG.exists() else {}
    if not isinstance(old, dict):
        raise RuntimeError('Invalid MARK II settings. No settings changed.')
    try:
        version = importlib.metadata.version('ezdxf').split('.')
        available = int(version[0]) == 1 and int(version[1]) >= 3
        if available:
            run('-c', 'import ezdxf; print("ezdxf", ezdxf.__version__)')
    except (importlib.metadata.PackageNotFoundError, ValueError, IndexError, subprocess.CalledProcessError):
        available = False
    if not available:
        run('-m', 'pip', 'install', '--disable-pip-version-check', '--timeout', '30', '--retries', '2', '-r', SKILL / 'requirements.txt')
    # Use a temporary file for an end-to-end generator/validator test.
    with tempfile.TemporaryDirectory(prefix='architect_check_') as tmp:
        output = Path(tmp) / 'A-001_PRELIMINARY.dxf'
        run(SKILL / 'scripts/generate_dxf.py', SKILL / 'assets/A-001.json', output)
        run(SKILL / 'scripts/validate_dxf.py', SKILL / 'assets/A-001.json', output)
        if not output.is_file():
            raise RuntimeError('DXF was not created.')
    # Preserve all settings, including unknown fields. Run with JARVIS closed.
    current = json.loads(CONFIG.read_text(encoding='utf-8-sig')) if CONFIG.exists() else {}
    if current != old:
        raise RuntimeError('Settings changed during setup. Close JARVIS and try again.')
    new = dict(current, architect=str(SKILL))
    backup = None
    if CONFIG.exists() and new != current:
        backup = ROOT / ('mark2_settings.before_architect_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.json')
        shutil.copy2(CONFIG, backup)
    if new != current or not CONFIG.exists():
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=ROOT, prefix='architect_settings_', suffix='.tmp', delete=False) as f:
            temp = Path(f.name)
            json.dump(new, f, ensure_ascii=False, indent=2)
        try:
            os.replace(temp, CONFIG)
        finally:
            temp.unlink(missing_ok=True)
    print('ARCHITECT READY:', SKILL)
    if backup:
        print('Previous settings backup:', backup)
    print('Start JARVIS and run ARCHITECT. DXF only; user approval required.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('INSTALL FAILED:', exc, file=sys.stderr)
        sys.exit(1)
