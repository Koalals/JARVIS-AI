"""Local Dota 2 GSI clock reminders. No game input, screenshots or network beyond loopback."""
from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
from pathlib import Path
import queue
import re
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parent
CONFIG = 'dota_stack_settings.json'
ENDPOINT = '/jarvis-dota-stacks'
ACTIVE = 'DOTA_GAMERULES_STATE_GAME_IN_PROGRESS'
ALERT = 'Стаки через десять секунд.'
MAX_LATE = 47
FRESH = 3.0
LOG = logging.getLogger('jarvis.dota_stacks')


def write_config(path, data):
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def read_config(root):
    cfg = json.loads((Path(root) / CONFIG).read_text(encoding='utf-8-sig'))
    if (type(cfg.get('port')) is not int or not 1024 <= cfg['port'] <= 65535
            or not isinstance(cfg.get('token'), str) or len(cfg['token']) < 24):
        raise ValueError('Invalid local Dota GSI configuration')
    return cfg


def route(text):
    # Vosk's general Russian dictionary often inflects "стак" as "стакан".
    # Only accept those variants in an explicit reminder command, never by
    # arbitrary substring matching in a music query or normal conversation.
    text = ' '.join(re.findall(r'[а-яa-z]+|[0-9]+', str(text or '').lower().replace('ё', 'е')))
    wake = {'джарвис', 'джервис', 'джарвисе', 'джервисе', 'jarvis'}
    words = [{'dota': 'дота', '2': 'два'}.get(word, word) for word in text.split()]
    if words and words[0] in wake:
        words.pop(0)
    if words and words[0] in {'пожалуйста', 'давай'}:
        words.pop(0)
    if words and words[-1] == 'пожалуйста':
        words.pop()
    # Optional explicit game qualifier, in either position.
    for suffix in (['в', 'дота', 'два'], ['в', 'доте', 'два'], ['в', 'доте'],
                   ['в', 'дота'], ['дота', 'два'], ['дота']):
        if len(words) > len(suffix) and words[-len(suffix):] == suffix:
            del words[-len(suffix):]
            break
    if words and words[0] in {'дота', 'доте'}:
        words.pop(0)
        if words and words[0] == 'два':
            words.pop(0)
    if not words:
        return None
    stack = {'стак', 'стаки', 'стака', 'стакам', 'стаках', 'стаков', 'стаком',
             'стаке', 'стакать', 'стакан', 'стакана', 'стаканы', 'стакане',
             'стаканам', 'стаканах', 'стаканов', 'стаканом', 'стаканами',
             'стек', 'стеки', 'стека', 'стеках', 'стеков', 'стеке',
             'стаканье', 'стакание', 'стакании'}
    reminders = {'напоминание', 'напоминания', 'напоминаний', 'напоминанье',
                 'оповещение', 'оповещения', 'оповещений', 'таймер', 'таймера',
                 'сигнал', 'сигналы', 'сигналов', 'уведомление', 'уведомления',
                 'уведомлений'}
    connectors = {'о', 'об', 'про', 'для', 'по'}
    shortcuts = {('таймер', 'леса'), ('лесной', 'таймер'), ('таймер', 'лесных', 'лагерей'),
                 ('напоминания', 'о', 'лесных', 'лагерях'), ('напоминание', 'о', 'лесных', 'лагерях'),
                 ('напоминаний', 'о', 'лесных', 'лагерях'), ('таймер', 'нейтралов'),
                 ('таймера', 'леса'), ('лесного', 'таймера'), ('таймера', 'лесных', 'лагерей'),
                 ('таймера', 'нейтралов')}
    def target(parts, direct=False):
        if tuple(parts) in shortcuts:
            return True
        if direct and len(parts) == 1 and parts[0] in {'стак', 'стаки', 'стек', 'стеки'}:
            return True
        if not parts or parts[0] not in reminders:
            return False
        rest = parts[1:]
        if rest and rest[0] in connectors:
            rest = rest[1:]
        # Vosk joins the preposition and gaming term: 'о стаках' ->
        # 'остатках'. Accept this only in a complete reminder/alert command.
        # Do not treat a bare 'остатки' or a general query as a Dota action.
        if len(rest) == 1 and rest[0] == 'остатках':
            return parts[0] in {
                'напоминание', 'напоминания', 'напоминаний', 'напоминанье',
                'оповещение', 'оповещения', 'оповещений',
                'уведомление', 'уведомления', 'уведомлений'}
        return len(rest) == 1 and rest[0] in stack
    if words[0] in {'включи', 'включить', 'активируй', 'запусти', 'выключи',
                    'выключить', 'отключи', 'отключить', 'деактивируй', 'останови'}:
        if target(words[1:], direct=True):
            enabled = words[0] in {'включи', 'включить', 'активируй', 'запусти'}
            return 'Готово.', ('dota_stack_timer', enabled)
    if words[0] in {'статус', 'проверь'} and target(words[1:], direct=True):
        return '', ('dota_stack_timer', 'status')
    if words[0] in {'напомни', 'напоминай'} and len(words) == 3 and words[1] in connectors and words[2] in stack:
        return 'Готово.', ('dota_stack_timer', True)
    return None


class Clock:
    """Consume actual game snapshots; never extrapolate clock from wall time."""
    def __init__(self, enabled=True):
        self.enabled = bool(enabled)
        self.active = False
        self.paused = None
        self.seconds = None
        self.seen = None
        self.match = None
        self.highest_alert = -1
        self.epoch = 0
        self.phase = None
        self.last_game_time = None
        self.last_alert = None

    def update(self, data, now):
        self.seen = now
        m = data.get('map') if isinstance(data, dict) else None
        if not isinstance(m, dict):
            self.active, self.paused, self.seconds = False, None, None
            return None
        state = m.get('game_state')
        clock = m.get('clock_time')
        pause = m.get('paused')
        mid = str(m.get('matchid', '0'))
        game_time = m.get('game_time')
        win = m.get('win_team')
        active = state == ACTIVE and type(clock) is int and clock >= 0 and type(pause) is bool and win in (None, '', 'none')
        if active:
            new_match = self.match is None or mid != self.match or self.phase in (
                'DOTA_GAMERULES_STATE_POST_GAME', 'DOTA_GAMERULES_STATE_HERO_SELECTION',
                'DOTA_GAMERULES_STATE_STRATEGY_TIME', 'DOTA_GAMERULES_STATE_PRE_GAME',
                'DOTA_GAMERULES_STATE_WAIT_FOR_PLAYERS_TO_LOAD', 'DOTA_GAMERULES_STATE_INIT')
            # Anonymous practice matches can reuse matchid=0. Recognize a reset,
            # not a small backwards clock correction or replay seek.
            if (mid in ('', '0') and type(game_time) is int and type(self.last_game_time) is int
                    and self.last_game_time - game_time > 30 and game_time < 20):
                new_match = True
            if new_match:
                self.epoch += 1
                self.highest_alert = -1
                self.last_alert = None
            self.match = mid
            self.last_game_time = game_time
        self.phase = state
        self.active, self.paused = active, pause if type(pause) is bool else None
        self.seconds = clock if type(clock) is int else None
        if not active or pause:
            return None
        minute, sec = divmod(clock, 60)
        if minute <= self.highest_alert or not 45 <= sec <= MAX_LATE:
            return None
        # Reserve even while disabled so toggling on does not replay a missed cue.
        self.highest_alert = minute
        if not self.enabled:
            return None
        self.last_alert = clock
        return (self.epoch, minute, now)

    def still_due(self, event, now):
        epoch, minute, issued = event
        return (self.enabled and self.active and self.paused is False and self.epoch == epoch
                and self.seconds is not None and self.seconds // 60 == minute
                and 45 <= self.seconds % 60 <= MAX_LATE and now - issued <= FRESH
                and self.seen is not None and now - self.seen <= FRESH)

    def status(self, now):
        return {'enabled': self.enabled, 'connected': self.seen is not None and now-self.seen <= FRESH,
                'active': self.active and self.seen is not None and now-self.seen <= FRESH,
                'clock_time': self.seconds, 'paused': self.paused, 'last_alert': self.last_alert,
                'seconds_since_update': None if self.seen is None else round(now-self.seen, 2)}


class LocalServer(HTTPServer):
    allow_reuse_address = False
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(1.5)
        return sock, addr


class Monitor:
    def __init__(self, root, voice_factory, other_speaking=lambda: False):
        self.root = Path(root)
        self.cfg = read_config(root)
        self.clock = Clock(self.cfg.get('enabled', True))
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.alerts = queue.Queue(maxsize=1)
        self.voice_factory = voice_factory
        self.other_speaking = other_speaking
        self.speech_status = 'waiting'
        monitor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def respond(self, code, data):
                body = json.dumps(data).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                if self.path != ENDPOINT + '/status':
                    self.respond(404, {})
                    return
                self.respond(200, monitor.status())
            def do_POST(self):
                if self.path != ENDPOINT:
                    self.respond(404, {})
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 65536:
                        self.respond(413, {})
                        return
                    data = json.loads(self.rfile.read(length))
                    auth = data.get('auth', {}) if isinstance(data, dict) else {}
                    token = auth.get('token') if isinstance(auth, dict) else None
                    if not isinstance(token, str) or not hmac.compare_digest(token.encode(), monitor.cfg['token'].encode()):
                        self.respond(403, {})
                        return
                except (ValueError, TypeError, OSError, UnicodeError):
                    self.respond(400, {})
                    return
                monitor.accept(data)
                self.respond(200, {'ok': True})

        self.server = LocalServer(('127.0.0.1', self.cfg['port']), Handler)
        self.http_thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .15}, daemon=True)
        self.voice_thread = threading.Thread(target=self._speak_loop, daemon=True)
        self.http_thread.start()
        self.voice_thread.start()
        LOG.info('Dota stack timer started on loopback port %s', self.cfg['port'])

    def status(self):
        with self.lock:
            return dict(self.clock.status(time.monotonic()), speech=self.speech_status, service='jarvis-dota-stacks')

    def accept(self, data):
        with self.lock:
            event = self.clock.update(data, time.monotonic())
            if event:
                LOG.info('Dota stack cue at %s', self.clock.seconds)
                try:
                    self.alerts.put_nowait(event)
                except queue.Full:
                    LOG.warning('Dota stack cue skipped: previous cue pending')

    def command(self, setting):
        if setting == 'status':
            status = self.status()
            if not status['enabled']:
                return 'Напоминания о стаках выключены.'
            if not status['connected']:
                return 'Напоминания включены. Ожидаю игровой таймер Dota.'
            if not status['active']:
                return 'Dota подключена. Ожидаю начало матча.'
            m, s = divmod(status['clock_time'], 60)
            return f'Таймер Dota: {m}:{s:02d}. ' + ('Игра на паузе.' if status['paused'] else 'Напоминания включены.')
        if type(setting) is not bool:
            raise ValueError('Invalid reminder setting')
        with self.lock:
            cfg = dict(self.cfg, enabled=setting)
            write_config(self.root / CONFIG, cfg)
            self.cfg = cfg
            self.clock.enabled = setting
        return 'Готово.'

    def _due(self, event):
        with self.lock:
            return not self.stop.is_set() and self.clock.still_due(event, time.monotonic())

    def _speech_state(self, state):
        with self.lock:
            self.speech_status = state

    def _speak_loop(self):
        while not self.stop.is_set():
            try:
                event = self.alerts.get(timeout=.2)
            except queue.Empty:
                continue
            try:
                # Don't queue a late reminder behind an existing Jarvis answer.
                while self._due(event) and self.other_speaking():
                    self.stop.wait(.08)
                if not self._due(event):
                    self._speech_state('skipped_late_or_paused')
                    continue
                import pythoncom
                pythoncom.CoInitialize()
                voice = None
                try:
                    voice = self.voice_factory()
                    if not self._due(event):
                        self._speech_state('skipped_late_or_paused')
                        continue
                    with self.lock:
                        sec = self.clock.seconds % 60
                    phrase = {45: ALERT, 46: "Стаки через девять секунд.", 47: "Стаки через восемь секунд."}.get(sec)
                    if phrase is None or not self._due(event):
                        self._speech_state('skipped_late_or_paused')
                        continue
                    voice.Speak(phrase, 17)
                    self._speech_state('speaking')
                    deadline = time.monotonic() + 8
                    while not voice.WaitUntilDone(50):
                        if self.stop.is_set() or time.monotonic() > deadline:
                            voice.Speak('', 3)
                            break
                    self._speech_state('spoken')
                finally:
                    voice = None
                    pythoncom.CoUninitialize()
            except Exception:
                self._speech_state('voice_error')
                LOG.exception('Dota stack reminder voice failed')

    def close(self):
        if self.stop.is_set():
            return
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()
        self.voice_thread.join(timeout=.3)


def start(root, voice_factory, other_speaking):
    try:
        return Monitor(root, voice_factory, other_speaking)
    except Exception:
        LOG.exception('Dota stack timer unavailable; other Jarvis features unchanged')
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--voice-test', action='store_true')
    args = parser.parse_args()
    if args.voice_test:
        import pythoncom
        pythoncom.CoInitialize()
        try:
            from jarvis import make_voice
            voice = make_voice()
            voice.Speak(ALERT, 16)
            del voice
        finally:
            pythoncom.CoUninitialize()
        print('VOICE TEST OK')
        return 0
    cfg = read_config(ROOT)
    try:
        with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{cfg["port"]}{ENDPOINT}/status', timeout=2) as r:
            state = json.load(r)
        if state.get('service') != 'jarvis-dota-stacks':
            raise ValueError('Unexpected local service')
        print(json.dumps(state, ensure_ascii=False, indent=2))
        print('GSI CONNECTED' if state['connected'] else 'WAITING FOR DOTA GSI')
        return 0
    except Exception as exc:
        print('STACK TIMER NOT REACHABLE:', exc)
        print('Start Jarvis, check jarvis.log and Steam launch option -gamestateintegration.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
