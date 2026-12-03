"""Local native messaging host, limited to fixed expiring send/preview jobs."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent
JOB = ROOT / '.telegram_web_v2_job.json'
ACK = ROOT / '.telegram_web_v2_ack.json'
HEARTBEAT = ROOT / '.telegram_web_v2_alive.json'
CLAIM = ROOT / '.telegram_web_v2_claim'
EXTENSION_ID = 'fefennjgdjhkhefpkdgnciibfdlogkpn'
STATUSES = {'ready','sent','login_or_ui','wrong_chat','wrong_chat_url','wrong_chat_title','header_missing','draft','draft_conflict','composer_blocked','active_tab','not_ready','unconfirmed','failed','debugger_unavailable','button_obscured'}


STAGES = {'tab_ready', 'button_ready', 'inserted', 'insert_not_confirmed', 'tab_search', 'script_error', 'before_click', 'chat_ready', 'clicked', 'editor_focus', 'click_attempt', 'confirmed', 'before_insert', 'send_button_missing', 'script_timeout', 'waiting_chat', 'delivery_unconfirmed', 'draft_matches', 'draft_conflict', 'composer_blocked', 'bubble_seen', 'bubble_pending', 'bubble_failed', 'gesture_started', 'gesture_released', 'draft_remaining', 'draft_cleared','debugger_attach','debugger_unavailable','button_obscured','cdp_pressed','cdp_released','verify_no_list','verify_no_new','verify_text_mismatch','bubble_status_missing','confirmed_other_tab'}

def read(path):
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def write(path, data):
    fd, name = tempfile.mkstemp(prefix='.jarvis_tg_host_', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(data, f)
        os.replace(name,path)
    finally: Path(name).unlink(missing_ok=True)


def frame(data):
    blob = json.dumps(data, separators=(',', ':')).encode('utf-8')
    return struct.pack('<I',len(blob)) + blob


def valid_job(job, now):
    return (isinstance(job, dict) and isinstance(job.get('id'),str)
            and re.fullmatch('[a-f0-9]{32}',job['id']) is not None
            and job.get('type') in {'send_mentions','preview_mentions'}
            and isinstance(job.get('message'),str)
            and re.fullmatch(r'(?:@[A-Za-z0-9_]{1,32} ){1,30}ВСЕ В ДОТУ',job['message']) is not None
            and type(job.get('expires')) in (int,float) and now < job['expires'] <= now + 60)


def claim(job):
    # Exclusive file per request prevents replay across browser process restarts.
    CLAIM.mkdir(exist_ok=True)
    p = CLAIM / job['id']
    try:
        with open(p,'x',encoding='ascii') as f: f.write(str(job['expires']))
    except FileExistsError: return False
    for f in CLAIM.iterdir():
        if f.name != job['id'] and re.fullmatch('[a-f0-9]{32}', f.name):
            try:
                if time.time() - f.stat().st_mtime > 86400: f.unlink()
            except OSError: pass
    return True


def main():
    if not any(arg.rstrip('/') == 'chrome-extension://' + EXTENSION_ID for arg in sys.argv[1:]): return 1
    if os.name == 'nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    closed = threading.Event()
    incoming, outgoing = sys.stdin.buffer,sys.stdout.buffer
    def receiver():
        try:
            while True:
                header = incoming.read(4)
                if len(header)!=4: break
                n=struct.unpack('<I',header)[0]
                if n<1 or n>4096: break
                body=incoming.read(n)
                if len(body)!=n: break
                result=json.loads(body)
                job=read(JOB)
                if (valid_job(job,time.time()) and isinstance(result,dict)
                    and result.get('id')==job['id'] and result.get('status') in STATUSES | {'progress'}
                    and (CLAIM / job['id']).is_file()):
                    stage=result.get('stage','')
                    stage=stage if isinstance(stage,str) and stage in STAGES else ''
                    if result['status']=='progress':
                        if read(ACK).get('id')==job['id'] and read(ACK).get('status') in STATUSES: continue
                        if not stage: continue
                    write(ACK,{'id':job['id'],'status':result['status'],'stage':stage})
        except (OSError,ValueError,TypeError): pass
        finally: closed.set()
    threading.Thread(target=receiver,daemon=True).start()
    next_heartbeat=0
    last_id=None
    while not closed.is_set():
        now=time.time()
        if now>=next_heartbeat:
            write(HEARTBEAT,{'time':now,'version':210});next_heartbeat=now+1
        job=read(JOB)
        if valid_job(job,now) and job['id']!=last_id:
            last_id=job['id']
            if read(ACK).get('id')!=last_id and claim(job):
                try:
                    outgoing.write(frame(job));outgoing.flush()
                except OSError: break
        closed.wait(.2)
    return 0

if __name__=='__main__': raise SystemExit(main())
