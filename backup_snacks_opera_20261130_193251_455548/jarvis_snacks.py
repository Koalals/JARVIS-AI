"""Explicit VkusVill mini-cheesecake protocol. No payment without UI consent."""
from __future__ import annotations
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parent
PRODUCT = 'https://vkusvill.ru/goods/chizkeyk-mini-nyu-york-23091/'
CART = 'https://vkusvill.ru/cart/'
PROFILE = ROOT / 'vkusvill_browser_profile'
PRODUCT_NAME = 'чизкейк мини нью йорк'
PAYMENT = ('К оплате', 'Перейти к оплате', 'Оплата', 'Оплатить')
_LOCK = threading.Lock()

class Halt(Exception): pass
class Cancelled(Halt): pass

def norm(value):
    return ' '.join(re.sub(r'[^\w\s]', ' ', str(value).casefold().replace('ё','е')).split())

def route(text):
    value = norm(text)
    value = re.sub(r'^(?:эй )?(?:дж[ае]р ?в[ие][сз]|jarvis)\b *', '', value)
    value = re.sub(r'^(?:мне нужен|мне нужно|запусти|включи|активируй|выполни) +', '', value)
    value = re.sub(r' пожалуйста$', '', value)
    if re.fullmatch(r'протокол вкус ?няш(?:ки|ек|ку|ка)', value):
        return '', ('vkusvill_snacks', False)
    if value in ('проверка протокола вкусняшки', 'тест протокола вкусняшки'):
        return '', ('vkusvill_snacks', True)
    return None

def check(cancel):
    if cancel(): raise Cancelled('Протокол остановлен.')

def at(page, url):
    a,b=urlsplit(page.url),urlsplit(url)
    return a.scheme=='https' and a.netloc.lower()=='vkusvill.ru' and a.path.rstrip('/')==b.path.rstrip('/')

def require(page, url, cancel):
    check(cancel)
    if not at(page,url): raise Halt('Сайт перенаправил страницу. Проверь окно ВкусВилла.')

def navigate(page,url,cancel):
    check(cancel)
    page.goto(url,wait_until='domcontentloaded',timeout=20000)
    require(page,url,cancel)

def until(fn,cancel,seconds=8):
    deadline=time.monotonic()+seconds
    while True:
        check(cancel)
        result=fn()
        if result: return result
        if time.monotonic()>=deadline:return None
        time.sleep(.2)

def visible_exact(page,labels,controls=False):
    # Handles, not nth() locators: a re-render may detach the handle but must not
    # silently redirect the click onto another matching element.
    matches=[]
    for label in labels:
        loc=page.get_by_text(label,exact=True)
        for i in range(min(loc.count(),50)):
            item=loc.nth(i)
            if not item.is_visible(): continue
            h=item.element_handle(timeout=600)
            if not h: continue
            if controls and not h.evaluate('''e=>{let b=e.closest('button,a,[role="button"],input[type="button"],input[type="submit"]');return !!b&&!b.disabled&&b.getAttribute('aria-disabled')!=='true'}'''):
                continue
            matches.append((label,h))
    return matches

def heading_ok(page):
    hs=page.locator('h1:visible')
    return hs.count()==1 and norm(hs.first.inner_text(timeout=700))==PRODUCT_NAME

def product_add(page):
    candidates=visible_exact(page,('В корзину',))
    return [(label,h) for label,h in candidates if h.evaluate('''e=>{
      for(let n=e;n&&n!==document.body;n=n.parentElement){
        const c=String(n.className||'').toLowerCase();
        if(/recommend|similar|upsell|cross.?sell|carousel|slider/.test(c))return false;
        if(n.querySelector('h1'))return true;
      }
      return false;
    }''')]

def cart_item(page):
    # Require a visible link for the exact SKU, with the exact product title.
    # If the site uses a different cart markup, do not claim verification.
    links=page.locator('a[href*="chizkeyk-mini-nyu-york-23091"]')
    for i in range(min(links.count(),50)):
        l=links.nth(i)
        if l.is_visible() and norm(l.inner_text(timeout=700))==PRODUCT_NAME:
            # Avoid product recommendation widgets, including Russian headings.
            in_rec=l.evaluate('''e=>{for(let n=e.parentElement;n&&n!==document.body;n=n.parentElement){let c=String(n.className||'').toLowerCase();if(/recommend|similar|upsell|cross.?sell|carousel|slider/.test(c))return true;}return false}''')
            if not in_rec:return True
    return False

def process(page,confirm,cancel,preview=False):
    navigate(page,PRODUCT,cancel)
    if not until(lambda:heading_ok(page),cancel):
        return 'Не удалось подтвердить товар. Проверь страницу вручную.'
    if preview:return 'Открыт чизкейк мини Нью-Йорк, сто граммов. Корзина не изменена.'
    # Inspect existing cart first; don't increase quantity when SKU is present.
    navigate(page,CART,cancel)
    existing=until(lambda:cart_item(page),cancel,seconds=3)
    if not existing:
        navigate(page,PRODUCT,cancel)
        if not until(lambda:heading_ok(page),cancel): raise Halt('Не удалось подтвердить товар.')
        add=until(lambda:product_add(page),cancel)
        if not add or len(add)!=1:
            navigate(page,CART,cancel)
            if not until(lambda:cart_item(page),cancel,seconds=3):
                return 'Не нашёл однозначную кнопку добавления. Проверь наличие, вход и адрес доставки.'
        else:
            require(page,PRODUCT,cancel)
            # Exactly one click; no retries even on a timeout.
            add[0][1].click(timeout=3500)
            check(cancel)
            time.sleep(1)
            navigate(page,CART,cancel)
    require(page,CART,cancel)
    if not until(lambda:cart_item(page),cancel,seconds=8):
        return 'Корзина открыта, но добавление чизкейка не подтверждено. Проверь её вручную.'
    options=until(lambda:visible_exact(page,PAYMENT,controls=True),cancel,seconds=5)
    if not options or len(options)!=1:
        return 'Чизкейк найден в корзине. Проверь адрес, условия доставки и перейди к оплате вручную.'
    label,handle=options[0]
    page.bring_to_front()
    # This may be a final purchase action. Always require the existing Jarvis
    # native yes/no dialog (default NO), and never perform it from a voice reply.
    snapshot=page.locator("body").inner_text(timeout=2000)
    accepted=confirm('Проверь открытое окно ВкусВилла: весь состав корзины, количество, адрес и итоговую сумму.\n\nНажать «'+label+'»? Это может оформить заказ и списать деньги.\n\nДа — нажать один раз. Нет — оставить корзину без оплаты.', 'Вкусняшки — подтверждение оплаты')
    if not accepted or cancel():return 'Корзина открыта. Оплата не нажата.'
    require(page,CART,cancel)
    # Do not click after the control disappeared or changed while awaiting consent.
    if not handle.is_visible() or norm(handle.inner_text())!=norm(label) or not cart_item(page) or page.locator("body").inner_text(timeout=2000)!=snapshot:
        return 'Страница изменилась. Оплата не нажата.'
    require(page,CART,cancel)
    handle.click(timeout=3500)
    return 'Кнопка оплаты нажата. Проверь результат в браузере.'

def edge_executable():
    candidates=[]
    for name in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
        if os.environ.get(name):candidates.append(Path(os.environ[name])/'Microsoft'/'Edge'/'Application'/'msedge.exe')
    for p in candidates:
        if p.is_file():return p
    raise Halt('Microsoft Edge не найден. Установи Edge и повтори команду.')

def endpoint():
    try:
        lines=(PROFILE/'DevToolsActivePort').read_text(encoding='utf-8').splitlines()
        port=int(lines[0]); path=lines[1]
        if not 1024<=port<=65535 or not re.fullmatch(r'/devtools/browser/[a-zA-Z0-9-]+',path):return None
        url=f'http://127.0.0.1:{port}'
        with build_opener(ProxyHandler({})).open(url+'/json/version',timeout=.6) as f:
            data=json.load(f)
        ws=urlsplit(data['webSocketDebuggerUrl'])
        if ws.scheme=='ws' and ws.hostname=='127.0.0.1' and ws.port==port and ws.path==path:return url
    except (OSError,ValueError,KeyError,IndexError):pass
    return None

def start_browser(cancel):
    url=endpoint()
    if url:return url
    check(cancel)
    PROFILE.mkdir(exist_ok=True)
    subprocess.Popen([str(edge_executable()),'--user-data-dir='+str(PROFILE),'--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--no-first-run','--no-default-browser-check','about:blank'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    url=until(endpoint,cancel,seconds=15)
    if not url:raise Halt('Не удалось подключиться к отдельному окну Edge. Закрой его и попробуй снова.')
    return url

def run(confirm,cancel=lambda:False,preview=False):
    if not _LOCK.acquire(blocking=False):return 'Протокол Вкусняшки уже выполняется.'
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.connect_over_cdp(start_browser(cancel),timeout=10000)
            if len(browser.contexts)!=1:raise Halt('Не удалось определить отдельный профиль ВкусВилла.')
            page=browser.contexts[0].new_page()
            page.set_default_timeout(3500)
            page.bring_to_front()
            return process(page,confirm,cancel,preview)
            # Do not call browser.close(): leave the visible checkout open.
    except Halt as e:return str(e)
    except ImportError:return 'Установи Playwright через INSTALL.cmd.'
    except Exception:
        logging.exception('VkusVill protocol failed; no automatic retries')
        return 'Не удалось завершить протокол. Проверь открытое окно ВкусВилла; повторных нажатий не было.'
    finally:_LOCK.release()

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--setup']:print(run(lambda *_:False,preview=True))
    else:raise SystemExit('Use --setup to open the product without adding it.')
