"""Native messaging host. Handles only one local, expiring open-tab request."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import struct
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
JOB = ROOT / '.telegram_web_job.json'
ACK = ROOT / '.telegram_web_ack.json'
HEARTBEAT = ROOT / '.telegram_web_alive.json'
EXTENSION_ID = 'fefennjgdjhkhefpkdgnciibfdlogkpn'


def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def write(path, data):
    tmp = path.with_suffix('.' + str(os.getpid()) + '.tmp')
    try:
        tmp.write_text(json.dumps(data), encoding='utf-8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def frame(data):
    blob = json.dumps(data, separators=(',', ':')).encode('utf-8')
    return struct.pack('<I', len(blob)) + blob


def valid_job(job, now):
    return (isinstance(job, dict) and isinstance(job.get('id'), str)
            and re.fullmatch('[a-f0-9]{32}', job['id']) is not None
            and type(job.get('expires')) in (int, float)
            and now < job['expires'] <= now + 60)


def main():
    # The registered browser host is restricted to the generated extension ID.
    if not any(arg.rstrip('/') == 'chrome-extension://' + EXTENSION_ID for arg in sys.argv[1:]):
        return 1
    closed = threading.Event()
    incoming = sys.stdin.buffer
    outgoing = sys.stdout.buffer
    def receiver():
        try:
            while True:
                header = incoming.read(4)
                if len(header) != 4:
                    break
                n = struct.unpack('<I', header)[0]
                if n < 1 or n > 4096:
                    break
                body = incoming.read(n)
                if len(body) != n:
                    break
                result = json.loads(body)
                job = read(JOB)
                if (valid_job(job, time.time()) and isinstance(result, dict)
                        and result.get('id') == job['id']
                        and result.get('status') in {'already_open', 'opened', 'failed'}):
                    write(ACK, {'id': job['id'], 'status': result['status']})
        except (OSError, ValueError, TypeError):
            pass
        finally:
            closed.set()
    threading.Thread(target=receiver, daemon=True).start()
    last_id = None
    next_heartbeat = 0
    while not closed.is_set():
        now = time.time()
        if now >= next_heartbeat:
            write(HEARTBEAT, {'time': now})
            next_heartbeat = now + 1
        job = read(JOB)
        if valid_job(job, now) and job['id'] != last_id:
            last_id = job['id']
            if read(ACK).get('id') != last_id:
                try:
                    outgoing.write(frame({'type': 'open', 'id': last_id, 'expires': job['expires']}))
                    outgoing.flush()
                except OSError:
                    break
        closed.wait(.25)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
