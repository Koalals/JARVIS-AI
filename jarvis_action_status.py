"""Concise command feedback, with detailed diagnostics retained in jarvis.log."""
from __future__ import annotations
import logging
import re

OK='Готово.'
FAIL='Не получается.'


def fail():return FAIL


def explicit_action(text):
    text=re.sub(r'^(?:эй[ ,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,.!?:;–—-]*','',text.strip(),flags=re.I)
    text=re.sub(r'^(?:пожалуйста|будь добр)[\s,]+','',text,flags=re.I)
    return bool(re.match(r'^(?:открой|открои|открою|запусти|закрой|выключи|включи|поставь|установи|выставь|измени|поменяй|продолжи|возобнови|найди|загугли|переключи|приостанови|останови|следующий|предыдущий|заверши)\b',text,re.I))


def dota_result(reply):
    # Asynchronous jobs report completion through dota_notice, not here.
    if reply=='Выполняю.' or (reply.startswith('[Dota ') and reply.endswith('Выполняю.')) or reply.startswith('Останавливаю поиск'):
        return ''
    if reply.startswith(('Автопринятие включено','Автопринятие отключено')):return OK
    return FAIL


def dota_notice(reply):
    logging.info('Dota notice: %s',reply)
    text=re.sub(r'^\[Dota [^\]]+\]\s*','',str(reply))
    if text.startswith(('Начался выбор героя','Двадцать минут истекли')):
        # These are unsolicited time/status notifications, not the answer to a command.
        return ''
    if text=='Готово.' or text.startswith(('Выбраны позиции:', 'Рейтинговый поиск запущен.', 'Поиск уже идёт', 'Поиск отменён.', 'Принятие отправлено.')):
        return OK
    return FAIL


def final_reply(action,reply,failed=False):
    logging.info('Action result %s: %s',action[0] if action else 'text',reply)
    if failed:return FAIL
    if not action:return reply
    kind,arg=action
    if kind in {'program','file','appid','steam','url','dialogue_clear','dialogue_start','dialogue_stop'}:
        # The Windows launch call returned without exception; not a claim that
        # the website finished loading, or that a game finished initializing.
        return OK
    if kind=='close_app_window':
        return OK if reply in {'Окно закрыто.','Окна закрыты.'} else FAIL
    if kind=='close_dota':
        # taskkill without /F is only a request. Do not call it success unless
        # the process actually stopped. This branch is normally bypassed by
        # the universal close-app handler, but remains for older routes.
        try:
            import subprocess,os
            from pathlib import Path
            exe=Path(os.environ.get('WINDIR',r'C:\Windows'))/'System32'/'tasklist.exe'
            for _ in range(8):
                r=subprocess.run([str(exe),'/FI','IMAGENAME eq dota2.exe','/FO','CSV','/NH'],capture_output=True,timeout=4,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if r.returncode!=0:return FAIL
                if b'dota2.exe' not in r.stdout.lower():return OK
                import time;time.sleep(.5)
        except Exception:pass
        return FAIL
    if kind=='yandex_music_local':return reply # Music module produces verified short results, except information queries.
    if kind=='dota':
        if arg.get('action') in {'analyze_draft','analyze_draft_request'}:return reply
        return dota_result(reply)
    if kind=='telegram_callup':
        if arg:return reply # Explicit preview, no message sent.
        return OK if reply.startswith('DOTA ALERT отправлено') else FAIL
    if kind=='ai_local':
        op=arg[0]
        if op in {'check_model','show','history'}:return reply
        if op=='run' or op=='open_dota':return reply if reply in {OK,FAIL,''} else FAIL
        if op in {'remember','clear','forget'}:
            return OK if reply.startswith(('Запомнил:','Долговременная память и текущий разговор очищены.','Навык удален.')) else FAIL
    # LLM questions are still questions, not execution status. run_plan emits
    # one of OK/FAIL/empty itself when it actually performed a plan.
    return reply


def plan_step(action,reply):
    kind,arg=action
    if kind=='dota':return dota_result(reply)
    if kind=='telegram_callup':return OK if reply.startswith('DOTA ALERT отправлено') else FAIL
    return OK if reply==OK else FAIL
