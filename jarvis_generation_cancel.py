"""Cancel only Jarvis's current local Ollama request; no model/process kill."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
import http.client
import socket
import threading
from urllib.error import HTTPError

_CURRENT = ContextVar('jarvis_generation_cancel', default=None)


class GenerationCancelled(Exception):
    pass


@contextmanager
def generation_scope(event):
    token = _CURRENT.set(event)
    try:
        check_cancelled()
        yield
        check_cancelled()
    finally:
        _CURRENT.reset(token)


def check_cancelled():
    event = _CURRENT.get()
    if event is not None and event.is_set():
        raise GenerationCancelled()


def read_ollama(request, timeout=180):
    """Use a dedicated loopback socket. Cancellation shuts it down even while
    the worker is blocked waiting for response headers or response bytes.
    The request context on Ollama is cancelled when it detects disconnect.
    """
    if request.full_url != 'http://127.0.0.1:11434/api/chat' or request.get_method() != 'POST':
        raise ValueError('Unexpected Ollama endpoint')
    check_cancelled()
    event = _CURRENT.get()
    conn = http.client.HTTPConnection('127.0.0.1', 11434, timeout=min(3.0, timeout))
    done = threading.Event()
    watcher = None
    response = None
    try:
        conn.connect()
        sock = conn.sock
        sock.settimeout(timeout)
        def watch():
            while not done.wait(.04):
                if event.is_set():
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
        if event is not None:
            watcher = threading.Thread(target=watch, daemon=True, name='Ollama cancel')
            watcher.start()
        check_cancelled()
        conn.request('POST', '/api/chat', body=request.data,
                     headers={'Content-Type': 'application/json', 'Connection': 'close'})
        response = conn.getresponse()
        check_cancelled()
        if not 200 <= response.status < 300:
            raise HTTPError(request.full_url, response.status, 'Ollama HTTP error', {}, None)
        data = response.read(2_000_001)
        check_cancelled()
        if len(data) > 2_000_000:
            raise ValueError('Ollama response too large')
        return data
    except HTTPError:
        check_cancelled()
        raise
    except (OSError, http.client.HTTPException):
        check_cancelled()
        raise OSError('Ollama connection failed') from None
    finally:
        done.set()
        if response is not None:
            response.close()
        conn.close()
        if watcher is not None:
            watcher.join(timeout=.3)
