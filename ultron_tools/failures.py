"""Bounded local failure journal. Input values and exception messages are never recorded."""
from collections import deque
from datetime import datetime
from threading import Lock

_EVENTS=deque(maxlen=150)
_LOCK=Lock()


def note(name,error):
    if type(error).__name__ in ('GenerationCancelled','CancelledError'):
        return
    # A single exception unwinding through several instrumented functions creates one event.
    if getattr(error,'_ul2_seen',False):return
    try:error._ul2_seen=True
    except (TypeError,AttributeError):pass
    with _LOCK:
        _EVENTS.append((datetime.now().astimezone().isoformat(timespec='seconds'),name,type(error).__name__))


def events():
    with _LOCK:return list(reversed(_EVENTS))


def report():
    rows=events()
    return '\n'.join(f'{at}   {key}   {kind}' for at,key,kind in rows) if rows else 'С запуска Джарвиса зарегистрированных ошибок нет.'


def clear():
    with _LOCK:_EVENTS.clear()
