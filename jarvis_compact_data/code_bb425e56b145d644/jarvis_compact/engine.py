import atexit
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

PACKAGE = Path(__file__).resolve().parent
CREATE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class Engine:
    def __init__(self, data):
        self.data = Path(data)
        self.lock = threading.RLock()
        self.process = None
        self.timer = None
        atexit.register(self.close)

    def close(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.process:
                proc, self.process = self.process, None
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(4)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                proc.stdin.close()
                proc.stdout.close()

    def start(self):
        if self.process and self.process.poll() is None:
            return
        self.close()
        py = self.data / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        args = [str(py), '-u', str(PACKAGE/'bark_worker.py'), str(self.data/'bark-small')]
        env = dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                   HF_HUB_DISABLE_TELEMETRY='1', PYTHONUTF8='1', TOKENIZERS_PARALLELISM='false')
        with (self.data/'bark.log').open('ab') as log:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=log, env=env, creationflags=CREATE_FLAGS)
        self.process = proc
        replies = self.replies = queue.Queue()
        def read():
            try:
                for line in proc.stdout:
                    replies.put(line)
            finally:
                replies.put(None)
        threading.Thread(target=read, daemon=True).start()

    def generate(self, kind, text, dest, seconds=10, cancel=None):
        def check():
            if cancel and cancel.is_set():
                raise InterruptedError('Генерация остановлена.')
        check()
        while not self.lock.acquire(timeout=.1):
            check()
        try:
            if self.timer:
                self.timer.cancel()
            self.start()
            req = {'kind': kind, 'text': text, 'seconds': seconds, 'out': str(Path(dest).resolve())}
            self.process.stdin.write(json.dumps(req).encode('ascii') + b'\n')
            self.process.stdin.flush()
            end = time.monotonic() + 1800 + max(seconds, len(text) / 8) * 120
            while time.monotonic() < end:
                check()
                try:
                    line = self.replies.get(timeout=.1)
                except queue.Empty:
                    continue
                if not line:
                    raise RuntimeError('Процесс Bark остановился. Подробности в bark.log.')
                reply = json.loads(line)
                if not reply['ok']:
                    raise RuntimeError(reply['error'])
                current = self.timer = threading.Timer(90, lambda: self._expire(current))
                current.daemon = True
                current.start()
                return reply
            raise TimeoutError('Истекло время генерации.')
        except BaseException:
            self.close()
            raise
        finally:
            self.lock.release()

    def _expire(self, ticket):
        with self.lock:
            if self.timer is ticket:
                self.close()
