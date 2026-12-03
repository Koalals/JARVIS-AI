import datetime
import json
from pathlib import Path
import queue
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from command_router import resolve_command, wake_command, is_interrupt
from launch_support import AppCatalog, web_address
from speech_input import capture_command, offer_audio, open_input
from setup_model import valid


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalog = AppCatalog(Path(self.temp.name) / 'shortcuts.json')
        self.catalog.ready = True
        self.catalog.apps = [{'name': name, 'kind': 'appid', 'target': name} for name in ('Telegram Desktop', 'Steam', 'Dota 2')]

    def route(self, phrase):
        return resolve_command(phrase, now=datetime.datetime(2026, 11, 29, 15, 42), catalog=self.catalog)

    def test_wake_variants(self):
        for name in ('Джарвис', 'Джар вис', 'Джервис', 'Jarvis', 'Эй, Джарвис', 'Джарвиз'):
            with self.subTest(name=name):
                self.assertEqual(wake_command(name + ', открой калькулятор'), 'открой калькулятор')
        self.assertEqual(wake_command('Джарвис'), 'Джарвис')
        self.assertIsNone(wake_command('открой калькулятор'))
        self.assertIsNone(wake_command('Джарвисный'))
        self.assertEqual(wake_command('открой калькулятор', True), 'открой калькулятор')

    def test_windows_apps(self):
        for phrase, target in [('Джарвис, открой калькулятор', 'calc.exe'), ('открой приложение блокнот', 'notepad.exe'), ('запусти проводник', 'explorer.exe')]:
            self.assertEqual(self.route(phrase)[1], ('program', target))

    def test_catalog(self):
        self.assertEqual(self.route('открой телеграм')[1], ('appid', 'Telegram Desktop'))
        self.assertEqual(self.route('открой стим')[1], ('appid', 'Steam'))
        self.assertEqual(self.route('открой доту два')[1], ('appid', 'Dota 2'))

    def test_web(self):
        self.assertEqual(self.route('открой ютуб')[1], ('url', 'https://www.youtube.com'))
        self.assertEqual(self.route('открой сайт example точка ком')[1], ('url', 'https://example.com'))
        self.assertEqual(self.route('открой сайт https://example.com/AbC?q=Test')[1], ('url', 'https://example.com/AbC?q=Test'))
        self.assertIsNone(web_address('file:///C:/Windows'))
        self.assertIsNone(web_address('javascript:alert(1)'))

    def test_custom_website(self):
        self.catalog.add('ютуб', 'url', 'https://example.com/Custom')
        self.assertEqual(self.route('открой ютуб')[1], ('url', 'https://example.com/Custom'))

    def test_search_not_dota(self):
        for phrase, query in [('найди в интернете космические новости', 'космические новости'), ('найди рецепт борща', 'рецепт борща'), ('загугли погоду', 'погоду')]:
            action = self.route(phrase)[1]
            self.assertEqual(action[0], 'url')
            self.assertEqual(parse_qs(urlsplit(action[1]).query)['q'], [query])

    def test_dota_routes(self):
        for phrase, expected in [('выбери роли один и пять', 'set_roles'), ('найди игру', 'find_match'), ('пикни пуджа', 'pick_hero'), ('проанализируй пик противника акс и пуджа на позициях один и три', 'analyze_draft')]:
            action = self.route(phrase)[1]
            self.assertEqual((action[0], action[1]['action']), ('dota', expected))
        self.assertEqual(self.route('выбери лучший фильм')[1][0], 'dialogue')

    def test_basic_replies(self):
        self.assertEqual(self.route('который час'), ('Сейчас 15:42.', None))
        self.assertEqual(self.route('какая сегодня дата'), ('Сегодня 29 ноября 2026 года.', None))
        self.assertEqual(self.route('Джарвис'), ('Слушаю.', None))
        self.assertIsNone(self.route('открой')[1])
        self.assertIsNone(self.route('найди в интернете')[1])
        self.assertTrue(is_interrupt('Стоп, Джервис'))
        self.assertFalse(is_interrupt('Джарвис, открой блокнот'))


class FakeRecognizer:
    def AcceptWaveform(self, data):
        self.data = json.loads(data)
        return 'text' in self.data
    def Result(self):
        return json.dumps(self.data)
    def PartialResult(self):
        return json.dumps(self.data)


class SpeechTests(unittest.TestCase):
    def run_capture(self, payloads, armed=False, cancelled=False):
        audio = queue.Queue()
        for payload in payloads:
            audio.put(json.dumps(payload).encode())
        cancel = threading.Event()
        if cancelled:
            cancel.set()
        events = []
        result = capture_command(FakeRecognizer(), audio, cancel, threading.Event(), 10 if armed else None, lambda k,d:events.append((k,d)), clock=lambda:0)
        return result, events

    def test_ignore_unaddressed_and_partial(self):
        result, events = self.run_capture([{'text':'открой блокнот'}, {'partial':'джарвис открой'}, {'text':'джарвис открой калькулятор'}])
        self.assertEqual(result, ('джарвис открой калькулятор','открой калькулятор'))
        self.assertIn(('partial','джарвис открой'), events)

    def test_armed(self):
        self.assertEqual(self.run_capture([{'text':'открой блокнот'}], armed=True)[0], ('открой блокнот','открой блокнот'))

    def test_cancelled(self):
        self.assertIsNone(self.run_capture([{'text':'джарвис открой блокнот'}], cancelled=True)[0])

    def test_timeout_without_execution(self):
        self.assertIsNone(capture_command(FakeRecognizer(), queue.Queue(), threading.Event(), threading.Event(), 1, lambda *_:None, clock=lambda:2))

    def test_audio_queue_bound(self):
        audio = queue.Queue(maxsize=1)
        offer_audio(audio, b'old')
        offer_audio(audio, b'new')
        self.assertEqual(audio.get_nowait(), b'new')

    def test_input_fallback(self):
        class Stream:
            def start(self): pass
            def close(self): self.closed = True
        class Device:
            def query_devices(self, *_): return {'default_samplerate': 44100}
            def check_input_settings(self, **kw):
                if kw['samplerate'] == 44100: raise ValueError('unsupported rate')
            def RawInputStream(self, **kw): self.stream = Stream(); return self.stream
        dev = Device()
        with open_input(dev, None, lambda *_:None) as rate:
            self.assertEqual(rate, 16000)
        self.assertTrue(dev.stream.closed)

    def test_model_check(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertFalse(valid(root))
            for name in ('am/final.mdl','conf/model.conf','graph/HCLr.fst','graph/Gr.fst'):
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.touch()
            self.assertTrue(valid(root))


if __name__ == '__main__':
    unittest.main()
