"""Local, opt-in Telegram callup for one small, explicitly configured group."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
# Keep login keys and session outside the project, archives and its logs.
DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'JarvisTelegram' / hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()[:16]
CONFIG = DATA / 'config.json'
COOLDOWN = 300
MAX_MEMBERS = 30
MESSAGE = 'DOTA ALERT'

class CallupError(Exception):
    pass


def atomic_json(path, data):
    tmp = path.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def exclusive():
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / 'busy.lock').open('a+b') as handle:
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise CallupError('Созыв уже выполняется или открыта его настройка.') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def load_config():
    try:
        cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
        if (type(cfg['api_id']) is not int or cfg['api_id'] <= 0 or
                not re.fullmatch(r'[0-9a-fA-F]{32}', cfg['api_hash']) or
                type(cfg['chat_id']) is not int or cfg['chat_id'] >= 0 or
                type(cfg['account_id']) is not int or cfg.get('enabled') is not True):
            raise ValueError()
        return cfg
    except (OSError, ValueError, TypeError, KeyError):
        raise CallupError('Созыв не настроен. Закрой Джарвиса и запусти Setup_Telegram.bat.') from None


def dependencies():
    try:
        from telethon import TelegramClient, types, utils, functions
    except ImportError:
        raise CallupError('Запусти Setup_Telegram.bat для установки Telethon.') from None
    return TelegramClient, types, utils, functions


def create_client(cfg):
    TelegramClient, _, _, _ = dependencies()
    return TelegramClient(str(DATA / 'account'), cfg['api_id'], cfg['api_hash'],
                          timeout=10, request_retries=0, connection_retries=1,
                          auto_reconnect=False, flood_sleep_threshold=0)


def is_group(entity, types):
    return (isinstance(entity, types.Chat) and not getattr(entity, 'deactivated', False)
            and not getattr(entity, 'migrated_to', None)) or (
        isinstance(entity, types.Channel) and getattr(entity, 'megagroup', False)
        and not getattr(entity, 'broadcast', False) and not getattr(entity, 'forum', False))


def utf16_len(text):
    return len(text.encode('utf-16-le')) // 2


def visible_name(user):
    username = getattr(user, 'username', None)
    if username and re.fullmatch(r'[A-Za-z0-9_]{1,32}', username):
        return '@' + username
    name = ' '.join(filter(None, [getattr(user, 'first_name', ''), getattr(user, 'last_name', '')]))
    # Remove line breaks and directional/control characters; never interpret as markup.
    import unicodedata
    name = ' '.join(''.join(c for c in name if unicodedata.category(c) not in {'Cc','Cf','Cs'}).split())
    return name[:48] or 'Участник'


def compose(users, own_id):
    """Return text and UTF-16 mention spans; no external data goes to an AI model."""
    text = MESSAGE
    mentions = []
    seen = set()
    for user in users:
        if user.id in seen:
            continue
        seen.add(user.id)
        if user.id == own_id or getattr(user, 'bot', False) or getattr(user, 'deleted', False):
            continue
        label = visible_name(user)
        text += '\n' if not mentions else ' '
        mentions.append((utf16_len(text), utf16_len(label), user))
        text += label
    if not mentions:
        raise CallupError('В чате нет других доступных участников для созыва.')
    if utf16_len(text) > 4096:
        raise CallupError('Список упоминаний слишком длинный. Сообщение не отправлено.')
    return text, mentions


def validate_members(users, expected):
    if type(expected) is not int or not 1 <= expected <= MAX_MEMBERS:
        raise CallupError(f'Созыв доступен только в небольших группах до {MAX_MEMBERS} участников с открытым списком.')
    if len({u.id for u in users}) != expected:
        raise CallupError('Telegram не предоставил полный список участников. Сообщение не отправлено.')


async def collect(client, entity):
    _, types, _, functions = dependencies()
    if isinstance(entity, types.Channel):
        result = await client(functions.channels.GetFullChannelRequest(entity))
        full = result.full_chat
        if getattr(full, 'participants_hidden', False):
            raise CallupError('Список участников скрыт. Сообщение не отправлено.')
        expected = getattr(full, 'participants_count', None)
    elif isinstance(entity, types.Chat):
        result = await client(functions.messages.GetFullChatRequest(entity.id))
        participants = result.full_chat.participants
        if not isinstance(participants, types.ChatParticipants):
            raise CallupError('Нет доступа к полному списку участников.')
        expected = len(participants.participants)
    else:
        raise CallupError('Выбранный чат не является обычной группой.')
    if type(expected) is not int or not 1 <= expected <= MAX_MEMBERS:
        raise CallupError(f'Группа должна содержать не более {MAX_MEMBERS} участников, список должен быть доступен.')
    users = await client.get_participants(entity, limit=MAX_MEMBERS + 1)
    validate_members(users, expected)
    return users


async def resolve_group(client, cfg):
    _, types, utils, _ = dependencies()
    # Resolve a numeric peer only; no search by names, no fallback to another chat.
    entity = await client.get_entity(cfg['chat_id'])
    if not is_group(entity, types) or utils.get_peer_id(entity) != cfg['chat_id']:
        raise CallupError('Настроенная группа недоступна или изменилась. Запусти Setup_Telegram.bat.')
    if getattr(entity, 'left', False) or getattr(entity, 'kicked', False):
        raise CallupError('Аккаунт больше не состоит в настроенной группе.')
    return entity


def invite_hash(link):
    m = re.fullmatch(r'https://t\.me/(?:\+|joinchat/)([A-Za-z0-9_-]+)', link.strip())
    return m.group(1) if m else None


async def verify_invite(client, entity, token):
    _, types, utils, functions = dependencies()
    if not token:
        return False
    try:
        result = await client(functions.messages.CheckChatInviteRequest(token))
        return isinstance(result, types.ChatInviteAlready) and utils.get_peer_id(result.chat) == utils.get_peer_id(entity)
    except Exception:
        return False


def message_link(entity, message_id, types, token=None):
    username = getattr(entity, 'username', None)
    if username and re.fullmatch(r'[A-Za-z0-9_]+', username):
        return 'tg://resolve?' + urlencode({'domain': username, 'post': message_id})
    if isinstance(entity, types.Channel):
        return 'tg://privatepost?' + urlencode({'channel': entity.id, 'post': message_id})
    if token:
        return 'tg://join?' + urlencode({'invite': token})
    return None


def check_cooldown(now=None):
    now = time.time() if now is None else now
    path = DATA / 'last_attempt.json'
    if path.exists():
        try:
            last = float(json.loads(path.read_text(encoding='utf-8'))['time'])
        except (OSError, ValueError, TypeError, KeyError):
            raise CallupError('Не удалось проверить защиту от повторной отправки.') from None
        if now - last < COOLDOWN:
            raise CallupError('Созыв недавно запускался. Повтори не раньше чем через 5 минут после предыдущей попытки.')
    return now


async def send_or_check(client, cfg, preview=False):
    _, types, utils, _ = dependencies()
    if not await client.is_user_authorized():
        raise CallupError('Telegram не авторизован. Запусти Setup_Telegram.bat.')
    me = await client.get_me()
    if me is None or me.id != cfg['account_id']:
        raise CallupError('Аккаунт Telegram изменился. Настрой созыв заново.')
    if not preview:
        check_cooldown()
    entity = await resolve_group(client, cfg)
    users = await collect(client, entity)
    if not any(u.id == me.id for u in users):
        raise CallupError('Не удалось подтвердить членство аккаунта в группе.')
    text, spans = compose(users, me.id)
    if preview:
        return f'Созыв готов: «{entity.title}», участников для упоминания: {len(spans)}. Сообщение не отправлено.', None
    entities = [types.InputMessageEntityMentionName(offset, length, utils.get_input_user(user))
                for offset, length, user in spans]
    # Reserve the cooldown BEFORE sending; no retry on timeout or lost acknowledgement.
    atomic_json(DATA / 'last_attempt.json', {'time': check_cooldown()})
    try:
        sent = await client.send_message(entity, text, formatting_entities=entities,
                                         parse_mode=None, link_preview=False, silent=False)
    except Exception as exc:
        raise CallupError(f'Отправка не подтверждена ({type(exc).__name__}). Проверь чат вручную; повторная отправка заблокирована на 5 минут.') from None
    if not getattr(sent, 'id', None):
        raise CallupError('Отправка не подтверждена. Проверь чат вручную; повторная отправка заблокирована на 5 минут.')
    token = cfg.get('invite')
    # A basic group has no documented direct message link; an optional, validated invite opens it.
    if not isinstance(entity, types.Channel) and token:
        try:
            if not await asyncio.wait_for(verify_invite(client, entity, token), timeout=5):
                token = None
        except TimeoutError:
            token = None
    uri = message_link(entity, sent.id, types, token)
    return f'DOTA ALERT отправлено в «{entity.title}». Упоминаний: {len(spans)}.', uri


async def operation(cfg, preview):
    client = create_client(cfg)
    try:
        await client.connect()
        return await send_or_check(client, cfg, preview)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


def run_callup(preview=False, open_app=None):
    try:
        with exclusive():
            cfg = load_config()
            reply, uri = asyncio.run(asyncio.wait_for(operation(cfg, preview), timeout=50))
        if preview:
            return reply
        if uri:
            try:
                os.startfile(uri)
                return reply + ' Открываю чат Telegram.'
            except OSError:
                pass
        if open_app:
            try:
                open_app()
                return reply + ' Открываю Telegram; чат при необходимости открой вручную.'
            except Exception:
                pass
        return reply + ' Не удалось открыть окно Telegram; проверь чат вручную.'
    except CallupError as exc:
        return str(exc)
    except TimeoutError:
        return 'Telegram не ответил вовремя. Проверь чат вручную перед повторной командой.'
    except Exception as exc:
        # Do not log account credentials, participants, or raw request text.
        return f'Созыв не завершён ({type(exc).__name__}). Проверь Telegram и настройки.'


async def setup():
    _, types, utils, _ = dependencies()
    print('Настройка локального созыва. Коды входа, api_hash и пароль никому не отправляй.')
    print('Получить api_id и api_hash: https://my.telegram.org → API development tools.')
    try:
        cfg = load_config()
        print('Найдена существующая настройка аккаунта. Будет использована текущая сессия.')
    except CallupError:
        cfg = {'api_id': int(input('api_id: ').strip()), 'api_hash': getpass('api_hash: ').strip()}
        if cfg['api_id'] <= 0 or not re.fullmatch(r'[0-9a-fA-F]{32}', cfg['api_hash']):
            raise CallupError('Некорректный api_id или api_hash.')
    client = create_client(cfg)
    try:
        await client.start(phone=lambda: input('Номер телефона с кодом страны: ').strip(),
                           code_callback=lambda: getpass('Код входа из Telegram: ').strip(),
                           password=lambda: getpass('Пароль двухэтапной проверки: '))
        me = await client.get_me()
        if not me or getattr(me, 'bot', False):
            raise CallupError('Нужен личный аккаунт Telegram, не бот.')
        print('Аккаунт:', visible_name(me))
        groups = [d for d in await client.get_dialogs() if is_group(d.entity, types)]
        if not groups:
            raise CallupError('Не найдено обычных групп (без тем).')
        for i, d in enumerate(groups, 1):
            print(f'{i}. {d.name} [ID {d.id}]')
        chosen = int(input('Номер игровой группы: ').strip())
        if not 1 <= chosen <= len(groups):
            raise CallupError('Номер группы вне списка.')
        group = groups[chosen - 1].entity
        users = await collect(client, group)
        _, spans = compose(users, me.id)
        if not any(u.id == me.id for u in users):
            raise CallupError('Не удалось подтвердить участие в группе.')
        token = None
        if isinstance(group, types.Chat):
            print('Для открытия обычной группы в Desktop можно указать действующую ссылку-приглашение (необязательно).')
            link = input('Ссылка https://t.me/+... или Enter: ').strip()
            if link:
                token = invite_hash(link)
                if not token or not await verify_invite(client, group, token):
                    raise CallupError('Ссылка не подтверждает выбранную группу. Настройка не сохранена.')
        print(f'Выбрана группа «{group.title}». Упоминаний: {len(spans)}. Команда «Созыв» отправит одно DOTA ALERT без дополнительного подтверждения.')
        print('Используй только в своей игровой группе, где участники согласны на такие уведомления.')
        if input('Для включения введи YES: ').strip() != 'YES':
            raise CallupError('Отменено. Новая настройка не сохранена.')
        cfg.update(chat_id=utils.get_peer_id(group), account_id=me.id, enabled=True, invite=token)
        atomic_json(CONFIG, cfg)
        print('TELEGRAM CALLUP CONFIGURED. Сообщение не отправлено.')
    finally:
        await client.disconnect()


async def disable():
    # Revoke the local session on Telegram, then delete local configuration.
    if CONFIG.exists():
        cfg = load_config()
        client = create_client(cfg)
        try:
            await client.connect()
            if await client.is_user_authorized():
                await client.log_out()
        finally:
            await client.disconnect()
    CONFIG.unlink(missing_ok=True)
    print('Созыв отключён. Проверь Telegram → Настройки → Устройства и заверши сессию Jarvis при необходимости.')


if __name__ == '__main__':
    try:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(errors='replace')
        with exclusive():
            asyncio.run(disable() if '--disable' in sys.argv else setup())
    except (KeyboardInterrupt, EOFError):
        print('Отменено.')
        sys.exit(1)
    except CallupError as exc:
        print(exc)
        sys.exit(1)
    except Exception as exc:
        print(f'Настройка не завершена ({type(exc).__name__}). Проверь данные и подключение.')
        sys.exit(1)
