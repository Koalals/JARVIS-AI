"""Native messaging host. Only a fixed, expiring, one-use protocol is accepted."""
import json, os, re, struct, sys, threading, time
from pathlib import Path
from jarvis_snacks import JOB,ACK,HEARTBEAT,CLAIMS,VERSION,STAGES,STATUSES,read,write,valid_limit
EXT_ID=(Path(__file__).resolve().parent/'snacks_extension_id.txt').read_text(encoding='ascii').strip()
def valid(j,now):
    return (isinstance(j,dict) and isinstance(j.get('id'),str) and re.fullmatch('[a-f0-9]{32}',j['id']) is not None
            and type(j.get('expires')) in (int,float) and now<j['expires']<=now+90
            and (j.get('type')=='preview' and type(j.get('max_rub')) is int and j['max_rub']==0 or j.get('type')=='purchase' and valid_limit(j.get('max_rub'))))
def claim(j):
    CLAIMS.mkdir(exist_ok=True)
    try:
        with (CLAIMS/j['id']).open('x') as f:f.write(str(j['expires']))
    except FileExistsError:return False
    for p in CLAIMS.iterdir():
        if p.name!=j['id'] and re.fullmatch('[a-f0-9]{32}',p.name):
            try:
                if time.time()-p.stat().st_mtime>86400:p.unlink()
            except OSError:pass
    return True

def frame(d):
    b=json.dumps(d,separators=(',',':')).encode();return struct.pack('<I',len(b))+b

def main():
    if not any(a.rstrip('/')=='chrome-extension://'+EXT_ID for a in sys.argv[1:]):return 1
    if os.name=='nt':
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(),os.O_BINARY);msvcrt.setmode(sys.stdout.fileno(),os.O_BINARY)
    done=threading.Event();inp=sys.stdin.buffer;out=sys.stdout.buffer;mu=threading.Lock()
    def send(d):
        with mu:out.write(frame(d));out.flush()
    def recv():
        try:
            while not done.is_set():
                h=inp.read(4)
                if len(h)!=4:break
                n=struct.unpack('<I',h)[0]
                if not 0<n<=4096:break
                b=inp.read(n)
                if len(b)!=n:break
                r=json.loads(b);j=read(JOB)
                if not isinstance(r,dict) or not valid(j,time.time()) or r.get('id')!=j['id'] or not (CLAIMS/j['id']).exists():continue
                if r.get('status')=='permit':
                    # No new mutation may be started after expiration or cancellation.
                    if r.get('stage') not in ('add_click','payment_click'):continue
                    old=read(ACK)
                    if old.get('id')==j['id'] and old.get('status') in STATUSES:continue
                    if j['type']!='purchase':continue
                    # Persist attempt before acknowledging, so reconnect cannot replay.
                    marker=CLAIMS/(j['id']+'_'+r['stage'])
                    try:
                        with marker.open('x') as f:f.write('1')
                    except FileExistsError:continue
                    write(ACK,{'id':j['id'],'status':'progress','stage':r['stage']})
                    if valid(read(JOB),time.time()) and read(JOB).get('id')==j['id']:send({'kind':'permit','id':j['id'],'stage':r['stage']})
                elif r.get('status') in set(STATUSES)|{'progress'} and r.get('stage') in STAGES:
                    old=read(ACK)
                    if old.get('id')==j['id'] and old.get('status') in STATUSES:continue
                    write(ACK,{'id':j['id'],'status':r['status'],'stage':r['stage']})
        except (OSError,ValueError,TypeError):pass
        finally:done.set()
    threading.Thread(target=recv,daemon=True).start()
    last=None;beat=0
    try:
        while not done.is_set():
            now=time.time()
            if now>=beat:write(HEARTBEAT,{'version':VERSION,'time':now});beat=now+1
            j=read(JOB)
            if last and (not valid(j,now) or j['id']!=last):send({'kind':'cancel','id':last});last=None
            if valid(j,now) and j['id']!=last and claim(j):last=j['id'];send({'kind':'job',**j})
            done.wait(.1)
    except OSError:pass
    finally:done.set()
    return 0
if __name__=='__main__':raise SystemExit(main())
