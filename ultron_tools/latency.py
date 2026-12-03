"""Local timing of actual AI jobs. Store only stage names and durations."""
from collections import deque
from threading import Lock
from datetime import datetime
_lock = Lock()
_recent = deque(maxlen=50)

def record(stage, seconds):
    with _lock:
        _recent.append((datetime.now().strftime('%H:%M:%S'), stage, round(max(0, seconds), 3)))

def report():
    with _lock:
        items = list(reversed(_recent))
    return '\n'.join((f'{at}   {elapsed:8.3f} с   {stage}' for at, stage, elapsed in items)) if items else 'Пока нет замеров. Создай бит или задай вопрос в режиме живого общения.'
