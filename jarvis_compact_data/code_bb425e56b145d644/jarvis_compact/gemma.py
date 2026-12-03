"""Private, CPU-only llama.cpp server. Bark has the GTX to itself."""
import atexit
import base64
import http.client
import json
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path
from .engine import CREATE_FLAGS

REPO = 'google/gemma-4-E2B-it-qat-q4_0-gguf'
REV = '675cff42a74c774d6cb76f76d8eacb49b48c9b93'
MODEL = 'gemma-4-E2B_q4_0-it.gguf'
PROJECTOR = 'gemma-4-E2B-it-mmproj.gguf'
ALIAS = 'jarvis-gemma-e2b'


def part(kind, data, mime=None):
    raw = base64.b64encode(data).decode('ascii')
    if kind == 'audio':
        return {'type':'input_audio', 'input_audio':{'data':raw, 'format':'wav'}}
    return {'type':'image_url', 'image_url':{'url':f'data:{mime or "image/jpeg"};base64,' + raw}}


class Gemma:
    def __init__(self, data):
        self.data = Path(data)
        self.lock = threading.RLock()
        self.process = None
        self.key = secrets.token_hex(24)
        self.port = None
        atexit.register(self.close)

    def close(self):
        with self.lock:
            if self.process is not None:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(4)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait()
                self.process = None

    def send(self, path, body=None, timeout=180, cancel=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        finished = threading.Event()
        if cancel:
            def watch():
                while not finished.wait(.08):
                    if cancel.is_set():
                        sock = conn.sock
                        if sock is not None:
                            try:
                                sock.shutdown(socket.SHUT_RDWR)
                            except OSError:
                                pass
                            return
            threading.Thread(target=watch,daemon=True).start()
        try:
            headers = {'Authorization':'Bearer ' + self.key, 'Content-Type':'application/json'}
            conn.request('POST' if body is not None else 'GET', path,
                         json.dumps(body).encode() if body is not None else None, headers)
            result = conn.getresponse()
            raw = result.read(4_000_000)
            if result.status != 200:
                raise RuntimeError(f'Gemma HTTP {result.status}: {raw[:400].decode(errors="replace")}')
            return json.loads(raw)
        finally:
            finished.set()
            conn.close()

    def start(self,cancel=None):
        with self.lock:
            if self.process and self.process.poll() is None:
                return
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                self.port = sock.getsockname()[1]
            exe, = list((self.data/'llama').rglob('llama-server.exe'))
            args = [str(exe), '-m', str(self.data/'gemma'/MODEL), '--mmproj',
                    str(self.data/'gemma'/PROJECTOR), '--host', '127.0.0.1', '--port',
                    str(self.port), '--api-key', self.key, '--alias', ALIAS, '-ngl', '0',
                    '-c', '4096', '-np', '1', '--jinja']
            with (self.data/'gemma.log').open('ab') as log:
                self.process = subprocess.Popen(args, cwd=exe.parent, stdin=subprocess.DEVNULL,
                                                stdout=log, stderr=log, creationflags=CREATE_FLAGS)
            for _ in range(360):
                if cancel and cancel.is_set():
                    self.close()
                    raise InterruptedError('Отменено.')
                if self.process.poll() is not None:
                    break
                try:
                    if self.send('/health', timeout=1).get('status') == 'ok':
                        return
                except (OSError, RuntimeError, ValueError):
                    pass
                time.sleep(.5)
            self.close()
            raise RuntimeError('Не удалось запустить Gemma. Открой gemma.log.')

    def chat(self, messages, tools=None, timeout=180, cancel=None, max_tokens=384):
        if cancel and cancel.is_set():
            raise InterruptedError('Отменено.')
        self.start(cancel)
        body = dict(model=ALIAS, messages=messages, temperature=0.1, max_tokens=max_tokens,
                    stream=False, chat_template_kwargs={'enable_thinking':False})
        if tools:
            body['tools'] = tools
        try:
            row = self.send('/v1/chat/completions',body,timeout,cancel)['choices'][0]['message']
        except (OSError,http.client.HTTPException):
            if cancel and cancel.is_set():
                raise InterruptedError('Отменено.') from None
            raise
        if cancel and cancel.is_set():
            raise InterruptedError('Отменено.')
        if not isinstance(row, dict) or not (row.get('tool_calls') or str(row.get('content') or '').strip()):
            raise ValueError('Gemma вернула пустой ответ.')
        return row

    def transcribe(self, wav):
        content = [{'type':'text','text':'Transcribe this recording in its original language, usually Russian. Output only the exact spoken words. If there is no intelligible speech, output [silence].'}, part('audio', wav)]
        s = self.chat([{'role':'user','content':content}], max_tokens=200).get('content','').strip()
        return '' if s.casefold() in ('[silence]', '[тишина]', 'тишина') else s
