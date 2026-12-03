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
MEMBERS = ROOT / 'telegram_mentions_members.json'
LEGACY_MEMBERS = ROOT / 'telegram_callup_members.json'
JOB = ROOT / '.telegram_web_v2_job.json'
ACK = ROOT / '.telegram_web_v2_ack.json'
HEARTBEAT = ROOT / '.telegram_web_v2_alive.json'
LAST = ROOT / '.telegram_web_v2_last_attempt.json'
LOCK = ROOT / '.telegram_web_v2_lock'
REPORT = ROOT / 'telegram_send210_report.json'
CHECK_REPORT = ROOT / 'telegram_check210_report.json'
STAGES = {'tab_ready', 'button_ready', 'inserted', 'insert_not_confirmed', 'tab_search', 'script_error', 'before_click', 'chat_ready', 'clicked', 'editor_focus', 'click_attempt', 'confirmed', 'before_insert', 'send_button_missing', 'script_timeout', 'waiting_chat', 'delivery_unconfirmed', 'draft_matches', 'draft_conflict', 'composer_blocked', 'bubble_seen', 'bubble_pending', 'bubble_failed', 'gesture_started', 'gesture_released', 'draft_remaining', 'draft_cleared','debugger_attach','debugger_unavailable','button_obscured','cdp_pressed','cdp_released','verify_no_list','verify_no_new','verify_text_mismatch','bubble_status_missing','confirmed_other_tab'}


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
        result = json.loads(path.read_text(encoding='utf-8-sig'))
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
        return h.get('version') == 210 and abs(time.time() - float(h['time'])) < 5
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
    'ready': 'Группа ВНИМАНИЕ и список упоминаний готовы. Сообщение не отправлено.',
    'members_missing': 'Список участников не подтверждён. Запусти SETUP_MEMBERS.cmd.',
    'sent': 'Готово.',
    'login_or_ui': 'Открой Telegram Web A и войди в свой аккаунт. Если уже вошёл, проверь расширение и группу.',
    'wrong_chat': 'Не удалось подтвердить ID и название группы ВНИМАНИЕ. Отправка отменена.',
    'wrong_chat_url': 'Адрес группы не подтвердился. Открой группу ВНИМАНИЕ в нужном аккаунте Opera GX и повтори проверку.',
    'wrong_chat_title': 'Адрес совпал, но название группы отличается. Проверь, что открыта именно группа ВНИМАНИЕ.',
    'header_missing': 'Заголовок группы не найден. Проверь вход в Telegram Web A, выбранный аккаунт и загрузку чата.',
    'draft_conflict': 'В группе остался другой черновик. Отправь его или очисти поле вручную, затем повтори созыв.',
    'composer_blocked': 'В группе открыто окно или режим ответа, редактирования либо пересылки. Закрой его и повтори созыв.',
    'draft': 'В группе есть черновик или режим ответа. Сообщение не отправлено.',
    'active_tab': 'Вкладка Telegram стала активной. Отправка отменена.',
    'not_ready': 'Группа подтверждена, но поле сообщения или список сообщений не готовы. Проверь загрузку чата и черновик.',
    'unconfirmed': 'Отправка не подтверждена. Проверь чат вручную, не повторяй команду.',
    'debugger_unavailable': 'Браузер не разрешил управление вкладкой. Проверь разрешение расширения и закрой DevTools этой вкладки.',
    'button_obscured': 'Кнопка отправки перекрыта или находится вне области вкладки. Сообщение не отправлено.',
    'failed': 'Не удалось выполнить команду через Telegram Web. Проверь расширение.',
    'bridge_missing': 'Расширение Jarvis не подключено. Открой opera://extensions и перезагрузи его.',
    'cooldown': 'Повтор созыва заблокирован на пять минут. Сначала проверь чат.',
}



def validate_members(values):
    if not isinstance(values, list) or not 1 <= len(values) <= 30:
        raise ValueError('Enter 1 to 30 usernames.')
    out=[]; seen=set()
    for name in values:
        if not isinstance(name,str) or not re.fullmatch(r'@[A-Za-z0-9_]{1,32}',name):
            raise ValueError('Invalid @username.')
        if name.casefold() not in seen:
            out.append(name); seen.add(name.casefold())
    return out


def member_message():
    cfg=read_json(MEMBERS)
    if cfg.get('chat') != '-1003752682733' or cfg.get('confirmed') is not True:
        raise ValueError('Member list not confirmed.')
    return ' '.join(validate_members(cfg.get('members'))) + ' ВСЕ В ДОТУ'


def configure_members():
    # No scraping, no contacts exported; review the list on the local machine.
    source=read_json(MEMBERS) or read_json(LEGACY_MEMBERS)
    try: old=validate_members(source.get('members'))
    except ValueError: old=[]
    print('Group: ВНИМАНИЕ. Check that every username belongs to this group.')
    if old: print('Current list:', ' '.join(old))
    print('Enter all recipients separated by spaces, or Enter to keep current list.')
    print('Exclude your own account and bots. A participant without @username cannot be tagged by this version.')
    text=input('Usernames: ').strip()
    members=validate_members([v if v.startswith('@') else '@'+v for v in re.split(r'[\s,;]+',text) if v] if text else old)
    print('Message preview:', ' '.join(members)+' ВСЕ В ДОТУ')
    if input('Save this exact recipient list? [y/N]: ').strip().casefold() not in ('y','yes','д','да'):
        print('Cancelled. No changes.'); return False
    atomic_json(MEMBERS,{'chat':'-1003752682733','confirmed':True,'members':members})
    print('MEMBERS OK:',len(members)); return True

def request(preview):
    try: message=member_message()
    except ValueError: return 'members_missing'
    if not preview:
        try: last = float(read_json(LAST).get('time', 0))
        except (ValueError, TypeError): last = time.time()
        if time.time() - last < 300: return 'cooldown'
    if not bridge_alive():
        if not opera_running(): start_opera_background()
        # Startup and alarm reconnect are allowed, but no job is exposed yet.
        deadline = time.monotonic() + 20
        while not bridge_alive() and time.monotonic() < deadline:
            time.sleep(.25)
        if not bridge_alive():
            try: atomic_json(CHECK_REPORT if preview else REPORT,{'version':'2.1.0','preview':bool(preview),'status':'bridge_missing','last_stage':'bridge_wait'})
            except OSError: pass
            return 'bridge_missing'
    job_id = uuid.uuid4().hex
    if not preview:
        atomic_json(LAST, {'time': time.time()})
    job = {'id': job_id, 'expires': time.time() + 26, 'type': 'preview_mentions' if preview else 'send_mentions', 'message': message}
    atomic_json(JOB, job)
    stage = ''
    started = time.monotonic()
    status = 'failed' if preview else 'unconfirmed'
    try:
        deadline = started + 26
        while time.monotonic() < deadline:
            result = read_json(ACK)
            if result.get('id') == job_id:
                reported = result.get('stage')
                if isinstance(reported,str) and reported in STAGES and reported != stage:
                    stage=reported; logging.info('Telegram send stage: %s',stage)
            if result.get('id') == job_id and result.get('status') in STATUS:
                s = result['status']
                if (preview and s == 'sent') or (not preview and s == 'ready'):
                    status = 'unconfirmed'
                else: status = s
                return status
            time.sleep(.2)
        return status
    finally:
        try: atomic_json(CHECK_REPORT if preview else REPORT,{'version':'2.1.0','preview':bool(preview),'status':status,'last_stage':stage,'elapsed_seconds':round(time.monotonic()-started,2)})
        except OSError: pass
        if read_json(JOB).get('id') == job_id:
            JOB.unlink(missing_ok=True)


def run(preview=False, verbose=False):
    try:
        with exclusive(): status = request(preview)
    except Exception as exc:
        logging.warning('Telegram Web command failed: %s', type(exc).__name__)
        status = 'failed' if preview else 'unconfirmed'
    logging.info('Telegram Web V2: %s', status)
    if verbose: print('TELEGRAM WEB STATUS:', status)
    if not preview and status == 'unconfirmed' and read_json(REPORT).get('last_stage') == 'draft_remaining':
        return 'Текст остался в поле ввода. Проверь чат и при необходимости отправь вручную. Не повторяй созыв.'
    if preview or verbose or status in {'sent','unconfirmed','cooldown','draft','draft_conflict','composer_blocked','bridge_missing','members_missing','debugger_unavailable','button_obscured'}:
        return STATUS[status]
    return 'Не получается.'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Check only; never sends a message')
    parser.add_argument('--open-only', action='store_true', help='Compatibility check; never sends')
    parser.add_argument('--setup-members', action='store_true')
    args=parser.parse_args()
    if args.setup_members:
        try:
            with exclusive(): ok=configure_members()
        except (OSError,ValueError,EOFError) as exc:
            print('MEMBERS NOT SAVED:',exc); raise SystemExit(1)
        raise SystemExit(0 if ok else 1)
    result = run(preview=True, verbose=True)
    print(result)
    raise SystemExit(0 if result == STATUS['ready'] else 1)
