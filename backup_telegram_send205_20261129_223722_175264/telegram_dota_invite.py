"""Fixed invitation through the local browser companion; no Telegram API."""
from __future__ import annotations
import argparse
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parent
JOB = ROOT / '.telegram_web_v2_job.json'
ACK = ROOT / '.telegram_web_v2_ack.json'
HEARTBEAT = ROOT / '.telegram_web_v2_alive.json'
LAST = ROOT / '.telegram_web_v2_last_attempt.json'
LOCK = ROOT / '.telegram_web_v2_lock'
MEMBERS = ROOT / 'telegram_callup_members.json'
MAX_MEMBERS = 10

def normalize_members(values):
    if not isinstance(values, list): raise ValueError('Expected a list of usernames')
    out = []
    seen = set()
    for raw in values:
        if not isinstance(raw, str): raise ValueError('Invalid username')
        name = raw.strip().removeprefix('@')
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{3,31}', name): raise ValueError('Invalid username: '+raw)
        if name.casefold() not in seen:
            seen.add(name.casefold()); out.append('@'+name)
    if not 1 <= len(out) <= MAX_MEMBERS: raise ValueError('Specify 1–10 different usernames')
    return out

def members():
    try: return normalize_members(read_json(MEMBERS).get('members'))
    except ValueError: return []

def setup_members():
    print('Enter current group members’ public @usernames, separated by spaces. Exclude yourself and bots.')
    print('Only members of ВНИМАНИЕ who expect the invitation. Up to 10 recipients.')
    old = members()
    if old: print('Current:', ' '.join(old))
    text = input('Usernames (Enter to cancel): ').strip()
    if not text: return
    names = normalize_members(re.split(r'[\s,;]+', text))
    print('Recipients:', ' '.join(names))
    if input('Save this list? [y/N]: ').strip().lower() != 'y': return
    atomic_json(MEMBERS, {'members':names})
    print('MEMBERS SAVED:',len(names))


def route(raw):
    text = ' '.join(re.findall(r'[^\W_]+', str(raw).casefold().replace('ё', 'е')))
    text = re.sub(r'^(?:эй )?(?:дж[ае]р\s*в[ие][сз]|jarvis)\s+', '', text)
    if text in {'созыв гоев', 'созыв гоев пожалуйста', 'созыв в доту'}:
        return '', ('telegram_dota_invite', False)
    if text in {'проверь созыв гоев', 'проверка созыва гоев', 'тест созыва гоев', 'проверь созыв в доту'}:
        return '', ('telegram_dota_invite', True)
    return None


def read_json(path):
    try:
        result = json.loads(path.read_text(encoding='utf-8'))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def atomic_json(path, data):
    fd, name = tempfile.mkstemp(prefix='.jarvis_tg_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


@contextlib.contextmanager
def exclusive():
    # OS releases lock on exit/crash. No stale lock file deletion races.
    with open(LOCK, 'a+b') as f:
        if f.seek(0, os.SEEK_END) == 0:
            f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            f.seek(0)
            if os.name == 'nt': msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(f, fcntl.LOCK_UN)


def bridge_alive():
    try:
        h = read_json(HEARTBEAT)
        return h.get('version') == 3 and abs(time.time() - float(h['time'])) < 5
    except (TypeError, ValueError, KeyError):
        return False


def opera_running():
    if os.name != 'nt':
        return True
    tasklist = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'System32' / 'tasklist.exe'
    r = subprocess.run([str(tasklist), '/FI', 'IMAGENAME eq opera.exe', '/FO', 'CSV', '/NH'],
                       capture_output=True, timeout=5, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise RuntimeError('Cannot check Opera process')
    return b'"opera.exe"' in r.stdout.lower()


def start_opera_background():
    from launch_support import find_opera_gx
    if os.name != 'nt': return False
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 7
    subprocess.Popen([str(find_opera_gx()), '--no-startup-window'], startupinfo=startup, shell=False)
    return True


STATUS = {
    'ready': 'Группа ВНИМАНИЕ подтверждена. Сообщения не отправлены.',
    'members_missing': 'Сначала настрой список участников через SETUP_MEMBERS.cmd.',
    'partial': 'Созыв выполнен частично. Проверь чат, не повторяй команду.',
    'sent': 'Готово.',
    'login_or_ui': 'Открой Telegram Web A и войди в свой аккаунт. Если уже вошёл, проверь расширение и группу.',
    'wrong_chat': 'Не удалось подтвердить ID и название группы ВНИМАНИЕ. Отправка отменена.',
    'wrong_chat_url': 'Адрес группы не подтвердился. Открой группу ВНИМАНИЕ в нужном аккаунте Opera GX и повтори проверку.',
    'wrong_chat_title': 'Адрес совпал, но название группы отличается. Проверь, что открыта именно группа ВНИМАНИЕ.',
    'header_missing': 'Заголовок группы не найден. Проверь вход в Telegram Web A, выбранный аккаунт и загрузку чата.',
    'draft': 'В группе есть черновик или режим ответа. Сообщение не отправлено.',
    'active_tab': 'Вкладка Telegram стала активной. Отправка отменена.',
    'not_ready': 'Группа подтверждена, но поле сообщения или список сообщений не готовы. Проверь загрузку чата и черновик.',
    'unconfirmed': 'Отправка не подтверждена. Проверь чат вручную, не повторяй команду.',
    'failed': 'Не удалось выполнить команду через Telegram Web. Проверь расширение.',
    'bridge_missing': 'Расширение Jarvis не подключено. Открой opera://extensions и перезагрузи его.',
    'cooldown': 'Повтор созыва заблокирован на пять минут. Сначала проверь чат.',
}


def request(preview):
    names = members()
    if not preview and not names: return 'members_missing'
    if not preview:
        try: last = float(read_json(LAST).get('time', 0))
        except (ValueError, TypeError): last = time.time()
        if time.time() - last < 300: return 'cooldown'
    if not bridge_alive():
        if not opera_running(): start_opera_background()
        # Startup and alarm reconnect are allowed, but no job is exposed yet.
        deadline = time.monotonic() + 35
        while not bridge_alive() and time.monotonic() < deadline:
            time.sleep(.25)
        if not bridge_alive(): return 'bridge_missing'
    job_id = uuid.uuid4().hex
    if not preview:
        atomic_json(LAST, {'time': time.time()})
    job = {'id': job_id, 'expires': time.time() + 55, 'type': 'preview_members' if preview else 'send_members', 'members': names}
    atomic_json(JOB, job)
    try:
        deadline = time.monotonic() + 55
        while time.monotonic() < deadline:
            result = read_json(ACK)
            if result.get('id') == job_id and result.get('status') in STATUS:
                s = result['status']
                if (preview and s == 'sent') or (not preview and s == 'ready'):
                    return 'unconfirmed'
                if type(result.get('sent_count')) is int: logging.info('Telegram confirmed sends: %d/%d',result['sent_count'],len(names))
                if result.get('stage'): logging.info('Telegram send stage: %s',result['stage'])
                return s
            time.sleep(.2)
        return 'failed' if preview else 'unconfirmed'
    finally:
        if read_json(JOB).get('id') == job_id:
            JOB.unlink(missing_ok=True)


def run(preview=False, verbose=False):
    try:
        with exclusive(): status = request(preview)
    except Exception as exc:
        logging.warning('Telegram Web command failed: %s', type(exc).__name__)
        status = 'failed' if preview else 'unconfirmed'
    logging.info('Telegram Web members: %s', status)
    if verbose: print('TELEGRAM WEB STATUS:', status)
    if preview or verbose or status in {'sent','unconfirmed','cooldown','partial','members_missing'}:
        return STATUS[status]
    return 'Не получается.'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Check only; never sends a message')
    parser.add_argument('--open-only', action='store_true', help='Compatibility check; never sends')
    parser.add_argument('--setup-members', action='store_true')
    args = parser.parse_args()
    if args.setup_members:
        try: setup_members()
        except (ValueError, OSError) as exc: print('SETUP FAILED:',exc); raise SystemExit(1)
        raise SystemExit(0)
    print('Configured recipients:',len(members()))
    result = run(preview=True, verbose=True)
    print(result)
    raise SystemExit(0 if result == STATUS['ready'] else 1)
