"""One fixed game invitation via the already authorized local Telegram API."""
from __future__ import annotations
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import time
import uuid
import telegram_callup as tg

ROOT = Path(__file__).resolve().parent
GROUP_ID = -1003752682733
GROUP_TITLE = 'внимание'
MESSAGE = 'ВСЕ В ДОТУ'
JOB = ROOT / '.telegram_web_job.json'
ACK = ROOT / '.telegram_web_ack.json'
HEARTBEAT = ROOT / '.telegram_web_alive.json'


def route(raw):
    text = ' '.join(re.findall(r'[^\W_]+', str(raw).casefold().replace('ё', 'е')))
    text = re.sub(r'^(?:эй )?(?:дж[ае]р\s*в[ие][сз]|jarvis)\s+', '', text)
    if text in {'созыв гоев', 'созыв гоев пожалуйста'}:
        return '', ('telegram_dota_invite', False)
    if text in {'проверь созыв гоев', 'проверка созыва гоев', 'тест созыва гоев'}:
        return '', ('telegram_dota_invite', True)
    return None


async def send_fixed(client, cfg, preview=False):
    _, types, utils, _ = tg.dependencies()
    if not await client.is_user_authorized():
        raise tg.CallupError('Telegram не авторизован. Запусти Setup_Telegram.bat.')
    me = await client.get_me()
    if not me or me.id != cfg['account_id'] or getattr(me, 'bot', False):
        raise tg.CallupError('Нужно подтвердить свой аккаунт Telegram заново.')
    if cfg.get('chat_id') != GROUP_ID:
        raise tg.CallupError('В Setup_Telegram.bat выбери группу ВНИМАНИЕ со скриншота, ID -1003752682733.')
    entity = await tg.resolve_group(client, cfg)
    if (not tg.is_group(entity, types) or utils.get_peer_id(entity) != GROUP_ID
            or ' '.join(str(entity.title).casefold().split()) != GROUP_TITLE):
        raise tg.CallupError('Название или ID группы не совпадает. Отправка отменена.')
    if preview:
        return 'Группа ВНИМАНИЕ подтверждена. Сообщение не отправлено.'
    # Use the existing shared anti-repeat lock/cooldown. No mass mentions, no retries.
    tg.atomic_json(tg.DATA / 'last_attempt.json', {'time': tg.check_cooldown()})
    try:
        sent = await client.send_message(entity, MESSAGE, parse_mode=None,
                                         link_preview=False, silent=False)
    except Exception as exc:
        raise tg.CallupError('Отправка не подтверждена; проверь чат вручную. Повтор заблокирован на 5 минут.') from exc
    if not getattr(sent, 'id', None):
        raise tg.CallupError('Отправка не подтверждена; проверь чат вручную.')
    return 'Сообщение отправлено.'


async def operation(cfg, preview):
    client = tg.create_client(cfg)
    try:
        await client.connect()
        return await send_fixed(client, cfg, preview)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def bridge_alive():
    try:
        return abs(time.time() - float(read_json(HEARTBEAT)['time'])) < 4
    except (TypeError, ValueError, KeyError):
        return False


def opera_running():
    # Do not launch a second browser process if the browser is already running.
    if os.name != 'nt':
        return True
    tasklist = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'System32' / 'tasklist.exe'
    r = subprocess.run([str(tasklist), '/FI', 'IMAGENAME eq opera.exe', '/FO', 'CSV', '/NH'],
                       capture_output=True, timeout=5,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode:
        raise RuntimeError('Cannot check Opera process')
    return b'"opera.exe"' in r.stdout.lower()


def start_opera_background():
    from launch_support import find_opera_gx
    if os.name != 'nt':
        return False
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 7  # SW_SHOWMINNOACTIVE: best effort, browser controls its own windows
    subprocess.Popen([str(find_opera_gx()), '--no-startup-window'],
                     startupinfo=startup, shell=False)
    return True


def open_web():
    """Only ask the companion to open a Telegram tab, not to send anything."""
    job_id = uuid.uuid4().hex
    tg.atomic_json(JOB, {'id': job_id, 'expires': time.time() + 42})
    try:
        cold_start = False
        if not bridge_alive():
            # Browser closed: allow its helper to create a minimized window.
            if not opera_running():
                cold_start = start_opera_background()
        deadline = time.monotonic() + (28 if cold_start else 8)
        while time.monotonic() < deadline:
            result = read_json(ACK)
            if result.get('id') == job_id:
                return result.get('status') in {'already_open', 'opened'}
            time.sleep(.2)
        return False
    finally:
        # Cancel any not-yet-processed request. No delayed opening on next startup.
        if read_json(JOB).get('id') == job_id:
            JOB.unlink(missing_ok=True)


def run(preview=False):
    try:
        with tg.exclusive():
            cfg = tg.load_config()
            result = asyncio.run(asyncio.wait_for(operation(cfg, preview), timeout=25))
            if preview:
                return result
            try:
                opened = open_web()
            except Exception as exc:
                logging.warning('Telegram Web companion failed: %s', type(exc).__name__)
                opened = False
            if opened:
                return 'Готово.'
            logging.warning('Telegram invitation sent; Web companion not confirmed')
            return 'Сообщение отправлено. Не удалось открыть Telegram Web.'
    except tg.CallupError as exc:
        logging.warning('Telegram invitation: %s', exc)
        if preview or 'не подтверждена' in str(exc).casefold():
            return str(exc)
        return 'Не получается.'
    except Exception as exc:
        logging.warning('Telegram invitation not confirmed: %s', type(exc).__name__)
        return 'Отправка не подтверждена. Проверь чат вручную.'


if __name__ == '__main__':
    import sys
    if '--open-only' in sys.argv:
        with tg.exclusive():
            print('TELEGRAM WEB OK' if open_web() else 'TELEGRAM WEB NOT CONFIRMED. Check the Opera extension.')
    else:
        print(run(preview=True))
