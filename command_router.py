"""Pure command routing, with no GUI or device dependencies."""
from __future__ import annotations
import datetime as dt
import json
from pathlib import Path
import re
from urllib.parse import quote_plus
from launch_support import resolve_open
from dota_commands import parse_dota_command

HEROES = json.loads((Path(__file__).resolve().parent / "dota" / "heroes.json").read_text(encoding="utf-8"))

HELP = ("Могу открыть приложение или сайт. В Dota: поставь позицию три и запусти игру, выбери роли один и пять, найди игру, пикни героя, отмени поиск. "
        "Могу проанализировать пик противника и предложить героев для позиций в рейтинговой игре или Captains Mode. "
        "Также могу назвать время, дату, найти что-нибудь в интернете и поддержать свободный разговор. "
        "Скажи «забудь разговор», чтобы очистить память, или «останови диалог», чтобы вернуться к командам.")
WAKE = re.compile(r"^(?:эй[\s,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)(?:\b|$)[\s,.!?:;–—-]*", re.I)
OPEN_VERB = r"(?:открой|открою|открои|открыть|откройте|запусти|запущу|запустить|запустите|включи|перейди на)"
# Short hesitation/recognition tokens immediately after an opening verb.
# Do not remove these from application names, URLs or ordinary conversation.
OPEN_FILLER = r"(?:мне|пожалуйста|и|э|эм|ну)"
STOP_GRAMMAR = ['пошёл нахуй джарвис', 'пошёл на хуй джарвис', 'джарвис пошёл нахуй', 'джарвис стоп', 'стоп джарвис', 'джарвис замолчи', 'замолчи джарвис', 'хватит', 'джарвис хватит', 'хватит джарвис', 'стоп', 'замолчи', 'остановись', 'джарвис остановись', 'останови генерацию', 'джарвис останови генерацию', '[unk]']


def is_interrupt(text):
    text = re.sub(r"[^\w\s]", " ", text.lower().replace("ё", "е"))
    text = re.sub(r"\b(?:дж[ае]р\s*в[ие][сз]|jarvis)\b", "джарвис", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text in {phrase.replace("ё", "е") for phrase in STOP_GRAMMAR[:-1]}


def wake_command(text: str, armed: bool = False):
    text = text.strip()
    match = WAKE.match(text)
    if match:
        return text[match.end():].strip() or "Джарвис"
    return text if armed and text else None


def resolve_command(raw: str, now=None, catalog=None):
    """Return a reply and a fixed action; never interpret input as shell code."""
    text = re.sub(r"[!?.,:;–—]", " ", raw.lower().replace("ё", "е"))
    text = re.sub(r"\s+", " ", text).strip()
    text = WAKE.sub("", text).strip()
    text = re.sub(r"^(?:пожалуйста|будь добр)\s+", "", text)
    text = re.sub(r"\s+пожалуйста$", "", text)
    now = now or dt.datetime.now()
    # JARVIS_TELEGRAM_CALLUP_V1
    if text in {"созыв", "созыв доты", "созыв дота", "сделай созыв", "объяви созыв"}:
        return "", ("telegram_callup", False)
    if text in {"проверка созыва", "проверь созыв", "тест созыва"}:
        return "", ("telegram_callup", True)
    if not text:
        return "Слушаю.", None
    if is_interrupt(raw):
        return "Команда отменена.", None
    if text in {"привет", "здравствуй", "ты здесь", "ты тут"}:
        return "На связи. Какую команду выполнить?", None
    if text in {"помощь", "команды", "что ты умеешь", "покажи команды"}:
        return HELP, None
    if text in {"который час", "сколько времени", "время", "скажи время", "сколько сейчас времени", "скажи который час", "сколько время", "какое сейчас время"}:
        return f"Сейчас {now.hour:02d}:{now.minute:02d}.", None
    if text in {"какая сегодня дата", "какое сегодня число", "дата", "какой сегодня день", "какая дата", "скажи дату", "какое число"}:
        months = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
        return f"Сегодня {now.day} {months[now.month - 1]} {now.year} года.", None
    if text in {"продолжим", "продолжи диалог", "включи диалог", "давай поговорим"}:
        return "Я снова в режиме диалога. Слушаю.", ("dialogue_start", None)
    source = WAKE.sub("", raw.strip()).strip()
    source = re.sub(r"^(?:пожалуйста|будь добр)[\s,]+", "", source, flags=re.I)
    source = re.sub(r"[,\s]+пожалуйста[.!?]*$", "", source, flags=re.I).rstrip("!?.,; ")
    if re.fullmatch(r"(?:запусти|начни|начинай)\s+(?:поиск(?:\s+(?:игры|матча))?|игру|матч)", text):
        return "", ("dota", parse_dota_command(text, HEROES))
    if re.fullmatch(OPEN_VERB + r"(?:\s+" + OPEN_FILLER + r")*", text, re.I):
        return "Назови приложение или сайт.", None
    # Vosk sometimes transcribes an imperative as a first-person verb.
    # Keep correction restricted to the opening verb, never application names or URLs.
    match = re.fullmatch(OPEN_VERB + r"[\s,]+(?:" + OPEN_FILLER + r"[\s,]+)*(.+)", source, re.I)
    if match:
        target = match.group(1)
        name = re.sub(r"^(?:приложение|программу)\s+", "", target.lower()).strip()
        if name == "автопринятие" and text == "включи автопринятие":
            return "", ("dota", {"action": "enable_auto_accept", "timeout_seconds": 1200})
        programs = {"блокнот": ("Блокнот", "notepad.exe"), "калькулятор": ("калькулятор", "calc.exe"),
                    "проводник": ("Проводник", "explorer.exe"), "рисовалку": ("Paint", "mspaint.exe"),
                    "пейнт": ("Paint", "mspaint.exe"), "paint": ("Paint", "mspaint.exe")}
        if name in programs:
            label, executable = programs[name]
            return f"Открываю {label}.", ("program", executable)
        return resolve_open(target, catalog)
    # Explicit internet search must never be treated as a game command.
    match = re.fullmatch(r"(?:найди в интернете|поищи в интернете|поищи|поиск|загугли)\s+(.+)", source, re.I)
    if match:
        query = match.group(1)
        return f"Ищу: {query}.", ("url", "https://www.google.com/search?q=" + quote_plus(query))
    if text in {"спасибо", "благодарю"}:
        return "Пожалуйста. Готов к следующей команде.", None
    if text in {"забудь разговор", "очисти память", "забудь наш разговор", "сотри разговор"}:
        return "Разговор забыт.", ("dialogue_clear", None)
    if text in {"останови диалог", "выключи диалог", "режим команд", "только команды"}:
        return "Хорошо. Вернулся к режиму команд.", ("dialogue_stop", None)
    if text in {"найди", "найди в интернете", "поищи", "поищи в интернете", "поиск", "загугли"}:
        return "Что нужно найти?", None
    if text in {"стоп", "отмена", "замолчи"}:
        return "Команда отменена.", None
    # Dota parsing is intentionally limited to explicit game-related intents.
    # The original parser interpreted ordinary questions and search queries as heroes/roles.
    dota_intent = (
        re.match(r"^(?:пикни|пик|поставь героя|выбери героя|выбери персонажа)\b", text)
        or re.match(r"^(?:выбери|поставь|поставлю|ставь|установи|назначь|выставь|запомни|выбрать|поставить)\s+(?:мне\s+)?(?:рол\w*|позици\w*)\b", text)
        or re.match(r"^(?:выбери|поставь|ставь|установи|назначь|выставь)\s+(?:мне\s+)?(?:[1-5]|один|одна|два|две|три|четыре|пять|перв\w*|втор\w*|трет\w*|четверт\w*|пят\w*)\s+(?:роль|позицию)\b", text)
        or re.match(r"^(?:роли|роль|позиции)\s+(?:[1-5]|один|одна|два|две|три|четыре|пять|перв\w*|втор\w*|трет\w*|четверт\w*|пят\w*)\b", text)
        or re.match(r"^(?:найди|начни искать|ищи)\s+(?:рейтинговую\s+)?(?:игру|матч)(?:$|\s+(?:на|роли|роль|позиции|позиция)\b)", text)
        or re.match(r"^(?:проанализируй|анализируй|разбери|оцени|посмотри)\s+(?:пик|пики)\b", text)
        or text in {"отмени поиск", "отмени поиск игры", "останови поиск", "стоп поиск", "отключи автопринятие", "выключи автопринятие", "не принимай игру", "включи автопринятие", "автоматически принимай игру", "принимай игру автоматически"}
    )
    if dota_intent:
        try:
            dota = parse_dota_command(text, HEROES)
            if dota is not None:
                return "", ("dota", dota)
        except ValueError as exc:
            return str(exc), None
        return "Не удалось разобрать команду Dota. Назови роли или героя точнее.", None
    # Preserve the short, unambiguous "выбери Пуджа" command, but never
    # route general requests beginning with "выбери" to the game.
    if re.match(r"^выбери\s+", text):
        from dota_commands import resolve_hero
        if resolve_hero(text.split(" ", 1)[1], HEROES):
            return "", ("dota", parse_dota_command(text, HEROES))
    match = re.fullmatch(r"найди\s+(.+)", source, re.I)
    if match:
        query = match.group(1)
        return f"Ищу: {query}.", ("url", "https://www.google.com/search?q=" + quote_plus(query))
    return "", ("dialogue", source)


# JARVIS_RED_PROTOCOL_V1
_protocol_original_wake = wake_command

def wake_command(text, armed=False):
    # A complete exact phrase is an additional wake command, not a substring.
    if isinstance(text, str):
        phrase = ' '.join(re.findall(r'[^\W_]+', text.casefold().replace('ё','е')))
        if phrase in ('протокол красная шапочка', 'протокол красной шапочки', 'протоколы красная шапочка', 'протоколы красной шапочки', 'протокола красная шапочка', 'протокола красной шапочки'):
            return 'протокол красная шапочка'
    return _protocol_original_wake(text, armed)
