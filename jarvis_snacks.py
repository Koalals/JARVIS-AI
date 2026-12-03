"""Fixed Opera GX VkusVill protocol; ordinary browser profile via native messaging."""
from __future__ import annotations
import contextlib, json, logging, os, re, subprocess, tempfile, time, threading, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parent
PRODUCT = 'https://vkusvill.ru/goods/chizkeyk-mini-nyu-york-23091/'
CART = 'https://vkusvill.ru/cart/'
CONFIG=ROOT/'snacks_settings.json'
JOB=ROOT/'.snacks_job.json'
ACK=ROOT/'.snacks_ack.json'
HEARTBEAT=ROOT/'.snacks_alive.json'
LAST=ROOT/'.snacks_last.json'
REPORT=ROOT/'snacks_report.json'
CLAIMS=ROOT/'.snacks_claims'
LOCK=ROOT/'.snacks_lock'
VERSION=11
STATUSES={
 'preview':'Товар открыт в Opera GX. Корзина не изменена.',
 'payment_clicked':'Кнопка оплаты нажата один раз. Проверь результат в Opera GX.',
 'unknown_payment':'Результат нажатия оплаты неизвестен. Проверь заказ в Opera GX, не повторяй команду.',
 'product_unknown':'Не удалось проверить точный чизкейк 100 граммов. Проверь открытую страницу.',
 'cart_unknown':'Не удалось проверить содержимое корзины. Проверь её в Opera GX.',
 'add_unknown':'Добавление не подтверждено. Проверь корзину. Повторных нажатий не было.',
 'cart_other':'В корзине есть другие товары. Автоматическая оплата остановлена.',
 'quantity_unknown':'Не удалось подтвердить, что чизкейк в корзине ровно один. Оплата не нажата.',
 'total_unknown':'Не удалось проверить итоговую сумму заказа. Оплата не нажата.',
 'over_limit':'Итоговая сумма превышает установленный лимит. Оплата не нажата.',
 'payment_missing':'Чизкейк в корзине, но однозначная кнопка оплаты недоступна. Проверь адрес, вход и доставку.',
 'cancelled':'Протокол остановлен. Уже выполненные действия не отменены.',
 'bridge_missing':'Расширение Вкусняшки не подключено. Открой opera://extensions и проверь его.',
 'failed':'Не удалось завершить протокол. Проверь окно Opera GX и отчёт.',
 'cooldown':'Повтор покупки заблокирован на пять минут. Проверь корзину и заказы.',
 'config_missing':'Сначала запусти SETUP_BROWSER.cmd и установи максимальную сумму заказа.',
}
STAGES={'start','cart','product','add_click','cart_verify','payment_click','done','preview'}

def norm(value):
    return ' '.join(re.sub(r'[^\w\s]', ' ', str(value).casefold().replace('ё','е')).split())

def route(text):
    value=norm(text)
    value=re.sub(r'^(?:эй )?(?:дж[ае]р ?в[ие][сз]|jarvis)\b *','',value)
    value=re.sub(r'^(?:мне нужен|мне нужно|запусти|включи|активируй|выполни) +','',value)
    value=re.sub(r' пожалуйста$','',value)
    if re.fullmatch(r'протокол вкус ?няш(?:ки|ек|ку|ка)',value):return '',('vkusvill_snacks',False)
    if value in ('проверка протокола вкусняшки','тест протокола вкусняшки'):return '',('vkusvill_snacks',True)
    return None

def read(path):
    try:
        d=json.loads(path.read_text(encoding='utf-8-sig'));return d if isinstance(d,dict) else {}
    except (OSError,ValueError):return {}

def write(path,data):
    fd,name=tempfile.mkstemp(prefix='.snacks_tmp_',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False)
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)

def valid_limit(x):return type(x) is int and 1<=x<=100000

def limit():
    d=read(CONFIG)
    return d.get('max_rub') if d.get('sku')==23091 and valid_limit(d.get('max_rub')) else None

def configure():
    print('Товар: чизкейк мини Нью-Йорк, 100 г, 1 шт., SKU 23091.')
    print('Укажи максимальную ИТОГОВУЮ сумму в рублях, включая доставку.')
    print('Голосовая команда сможет нажать оплату без диалога в Jarvis, если все проверки пройдены.')
    current=limit();text=input('Лимит, RUB'+(f' [{current}]' if current else '')+': ').strip()
    v=int(text) if text else current
    if not valid_limit(v):raise ValueError('Нужен целый положительный лимит в рублях (до 100000).')
    write(CONFIG,{'sku':23091,'max_rub':v});print('SNACKS LIMIT OK:',v,'RUB')

def alive():
    h=read(HEARTBEAT)
    try:return h.get('version')==VERSION and abs(time.time()-float(h['time']))<5
    except (KeyError,ValueError,TypeError):return False

def open_opera(url=PRODUCT):
    from launch_support import find_opera_gx
    exe=find_opera_gx()
    subprocess.Popen([str(exe),url],shell=False)

@contextlib.contextmanager
def exclusive():
    with open(LOCK,'a+b') as f:
        if f.seek(0,os.SEEK_END)==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)

def request(cancel,preview):
    cap=0 if preview else limit()
    if cap is None:return 'config_missing'
    if cancel():return 'cancelled'
    if not preview:
        try: last=float(read(LAST).get('time',0))
        except (ValueError,TypeError):return 'cooldown'
        if time.time()-last<300:return 'cooldown'
    if not alive():
        open_opera()
        end=time.monotonic()+20
        while time.monotonic()<end and not alive():
            if cancel():return 'cancelled'
            time.sleep(.2)
        if not alive():return 'bridge_missing'
    if cancel():return 'cancelled'
    jid=uuid.uuid4().hex; stage='start'; status='failed'; expiry=time.time()+85
    if not preview:write(LAST,{'time':time.time()})
    write(JOB,{'id':jid,'type':'preview' if preview else 'purchase','expires':expiry,'max_rub':cap})
    try:
        while time.time()<expiry:
            r=read(ACK)
            if r.get('id')==jid:
                if r.get('stage') in STAGES:stage=r['stage']
                if r.get('status') in STATUSES:
                    status=r['status'];return status
            if cancel():
                status='unknown_payment' if stage=='payment_click' else 'cancelled';return status
            time.sleep(.15)
        status='unknown_payment' if stage=='payment_click' else 'failed';return status
    finally:
        if read(JOB).get('id')==jid:JOB.unlink(missing_ok=True)
        write(REPORT,{'version':'1.1','preview':bool(preview),'status':status,'stage':stage})

def run(confirm=None,cancel=lambda:False,preview=False):
    # Signature is retained for existing Jarvis 1.0 hook. No Jarvis confirmation dialog.
    try:
        with exclusive(): status=request(cancel,preview)
    except (OSError,RuntimeError,ImportError):
        logging.exception('VkusVill Opera GX protocol failed');status='failed'
    except Exception:
        logging.exception('VkusVill protocol failed');status='failed'
    if status in ('bridge_missing','config_missing','cooldown'):
        try:write(REPORT,{'version':'1.1','preview':bool(preview),'status':status,'stage':'start'})
        except OSError:pass
    logging.info('VkusVill: %s',status)
    return STATUSES[status]

if __name__=='__main__':
    import sys
    try:
        if sys.argv[1:]==['--setup']:
            configure();print(run(preview=True))
        elif sys.argv[1:]==['--check']:print(run(preview=True))
        elif sys.argv[1:]==['--report']:print(json.dumps(read(REPORT),ensure_ascii=False,indent=2))
        else:raise SystemExit('Use --setup, --check or --report. No CLI payment.')
    except (OSError,ValueError,EOFError) as e:print('SETUP FAILED:',e);raise SystemExit(1)
