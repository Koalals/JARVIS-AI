"""Installed application discovery and web-address routing for Jarvis."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import threading
import logging
from urllib.parse import quote_plus, urlsplit


ROOT = Path(__file__).resolve().parent
CUSTOM = ROOT / 'my_shortcuts.json'
ALIASES = {
    'телеграм': 'telegram', 'телеграм десктоп': 'telegram desktop', 'телеграмм десктоп': 'telegram desktop', 'телеграмм': 'telegram', 'дискорд': 'discord',
    'стим': 'steam', 'хром': 'chrome', 'гугл хром': 'chrome',
    'файрфокс': 'firefox', 'фаерфокс': 'firefox', 'эдж': 'edge',
    'ворд': 'word', 'эксель': 'excel', 'эксэль': 'excel', 'пауэрпоинт': 'powerpoint',
    'автокад': 'autocad', 'авто кад': 'autocad', 'кодекс': 'codex',
    'вс код': 'visual studio code', 'вижуал студио код': 'visual studio code',
    'спотифай': 'spotify', 'зум': 'zoom', 'обс': 'obs studio',
    'ватсап': 'whatsapp', 'вотсап': 'whatsapp', 'эпик геймс': 'epic games launcher',
    'dota': 'dota 2', 'дотка': 'dota 2', 'дотку': 'dota 2', 'дота ту': 'dota 2',
    'кс': 'counter strike 2', 'кс 2': 'counter strike 2', 'cs': 'counter strike 2',
    'cs 2': 'counter strike 2', 'контр страйк': 'counter strike 2',
    'контр страйк 2': 'counter strike 2', 'каунтер страйк': 'counter strike 2',
    'каунтер страйк 2': 'counter strike 2', 'майнкрафт': 'minecraft',
    'майнкрафт лаунчер': 'minecraft launcher', 'роблокс': 'roblox',
    'гта 5': 'grand theft auto v', 'gta 5': 'grand theft auto v', 'гта пять': 'grand theft auto v',
    'гта': 'grand theft auto', 'блендер': 'blender', 'фотошоп': 'photoshop',
    'ноушен': 'notion', 'обсидиан': 'obsidian', 'тимс': 'teams',
    'бателнет': 'battle net', 'батлнет': 'battle net', 'близзард': 'battle net',
    'вар тандер': 'war thunder', 'пабг': 'pubg', 'раст': 'rust',
    'фазмофобия': 'phasmophobia', 'террария': 'terraria', 'валхейм': 'valheim',
}
TRANSLIT = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
                    ['a','b','v','g','d','e','e','zh','z','i','y','k','l','m','n','o','p','r','s','t','u','f','h','ts','ch','sh','sch','','y','','e','yu','ya']))
SITES = {
    'браузер': 'https://www.google.com', 'гугл': 'https://www.google.com', 'google': 'https://www.google.com',
    'ютуб': 'https://www.youtube.com', 'ютюб': 'https://www.youtube.com', 'youtube': 'https://www.youtube.com',
    'яндекс': 'https://ya.ru', 'вконтакте': 'https://vk.com', 'вк': 'https://vk.com',
    'википедия': 'https://ru.wikipedia.org', 'гитхаб': 'https://github.com', 'github': 'https://github.com',
    'чат джипити': 'https://chatgpt.com', 'chatgpt': 'https://chatgpt.com',
}
EXCLUDED = re.compile(r'удал(?:ить|ение)|деинстал|uninstall|unins\d*', re.I)
HELPER = re.compile(r'(?:^|[\s_.-])(?:uninstall(?:er)?|unins\d*|setup|installer|update(?:r)?|repair|crash(?:pad|reporter|handler)?|helper|service|svc|redist|redistributable|vcredist|maintenancetool)(?:$|[\s_.-])', re.I)


def is_app_exe(path):
    return (path.is_absolute() and path.suffix.casefold() == '.exe' and path.is_file()
            and not EXCLUDED.search(path.stem) and not HELPER.search(path.stem)
            and path.stem.casefold() not in {'msiexec', 'rundll32', 'regsvr32', 'cmd', 'powershell', 'pwsh', 'wscript', 'cscript', 'mshta'})


def registry_path(value):
    if not isinstance(value, str):
        return None
    value = os.path.expandvars(value.strip()).strip()
    if value.startswith('"'):
        match = re.match(r'^"([^"\r\n]+)"(?:\s*,\s*-?\d+)?$', value)
        if not match:
            return None
        value = match.group(1)
    else:
        value = re.sub(r',\s*-?\d+$', '', value).strip()
    return Path(value) if value else None


def registry_value(winreg, key_handle, name, default=None):
    try:
        return winreg.QueryValueEx(key_handle, name)[0]
    except OSError:
        return default


def read_vdf(path):
    # Valve KeyValues: quoted strings, braces, and line comments.
    raw = path.read_text(encoding='utf-8-sig', errors='replace')
    tokens = re.compile(r'"((?:\\.|[^"\\])*)"|([{}])|//[^\r\n]*')
    stack = [{}]
    pending = None
    for match in tokens.finditer(raw):
        quoted, brace = match.groups()
        if quoted is not None:
            value = re.sub(r'\\([\\"])', r'\1', quoted)
            if pending is None:
                pending = value.casefold()
            else:
                stack[-1][pending] = value
                pending = None
        elif brace == '{':
            if pending is None or len(stack) >= 64:
                raise ValueError('Malformed VDF')
            child = {}
            stack[-1][pending] = child
            stack.append(child)
            pending = None
        elif brace == '}':
            if pending is not None or len(stack) == 1:
                raise ValueError('Malformed VDF')
            stack.pop()
    if len(stack) != 1 or pending is not None:
        raise ValueError('Malformed VDF')
    return stack[0]


def steam_games(roots):
    """Read local manifests from Steam and its configured libraries."""
    libraries = {}
    for root in roots:
        root = Path(root)
        if not root.is_absolute() or not (root / 'steamapps').is_dir():
            continue
        libraries.setdefault(str(root).casefold(), root)
        for config in (root / 'steamapps/libraryfolders.vdf', root / 'config/libraryfolders.vdf'):
            try:
                rows = read_vdf(config).get('libraryfolders', {})
                for number, item in rows.items():
                    if not number.isdigit():
                        continue
                    value = item.get('path') if isinstance(item, dict) else item
                    if isinstance(value, str):
                        library = Path(value)
                        if library.is_absolute() and (library / 'steamapps').is_dir():
                            libraries.setdefault(str(library).casefold(), library)
            except (OSError, ValueError, AttributeError):
                continue
    found = {}
    for library in libraries.values():
        for manifest in (library / 'steamapps').glob('appmanifest_*.acf'):
            try:
                state = read_vdf(manifest).get('appstate', {})
                appid, name, folder = (state.get(x, '') for x in ('appid', 'name', 'installdir'))
                if (not re.fullmatch(r'[1-9][0-9]{0,9}', appid) or manifest.stem != 'appmanifest_' + appid
                        or not name.strip() or EXCLUDED.search(name) or not folder
                        or folder in {'.', '..'} or '/' in folder or '\\' in folder or ':' in folder):
                    continue
                if not int(state.get('stateflags', '0')) & 4:
                    continue
                if not (library / 'steamapps/common' / folder).is_dir():
                    continue
                if name.casefold().startswith(('steamworks common redistributables', 'steam linux runtime', 'proton ')):
                    continue
                found.setdefault(appid, {'name': name.strip(), 'kind': 'steam', 'target': appid})
            except (OSError, ValueError, AttributeError, TypeError):
                continue
    return list(found.values())


def steam_roots(winreg):
    roots = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r'Software\Valve\Steam', 0, winreg.KEY_READ | view) as base:
                    for field in ('SteamPath', 'InstallPath', 'SteamExe'):
                        path = registry_path(registry_value(winreg, base, field))
                        if path:
                            roots.append(path.parent if field == 'SteamExe' else path)
            except OSError:
                continue
    for field in ('ProgramFiles(x86)', 'ProgramFiles', 'ProgramW6432'):
        if os.environ.get(field):
            roots.append(Path(os.environ[field]) / 'Steam')
    return roots


def compact(name):
    return re.sub(r'[^a-z0-9]', '', key(name))


def registered_executable(name, icon, location):
    # DisplayIcon may identify the actual executable, but can also point to a DLL,
    # updater, or an uninstall tool. Fall back only to a strong name match in the
    # recorded install directory (no recursive scan of the disk).
    path = registry_path(icon)
    if path and is_app_exe(path):
        return path
    root = registry_path(location)
    if not root or not root.is_absolute() or not root.is_dir() or root == Path(root.anchor):
        return None
    wanted = {compact(name), compact(root.name)} - {''}
    candidates = []
    for directory in (root, root / 'bin', root / 'bin64', root / 'x64', root / 'app', root / 'bin/x64', root / 'bin/Win64'):
        try:
            for exe in directory.glob('*.exe'):
                if is_app_exe(exe) and compact(exe.stem) in wanted:
                    candidates.append(exe)
        except OSError:
            continue
    return candidates[0] if len(candidates) == 1 else None


def installed_registry_apps(winreg):
    found = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\Uninstall', 0, winreg.KEY_READ | view) as base:
                    for i in range(winreg.QueryInfoKey(base)[0]):
                        try:
                            subname = winreg.EnumKey(base, i)
                            if re.fullmatch(r'Steam App \d+', subname, re.I):
                                continue  # Launch Steam games from their manifests, not DisplayIcon.
                            with winreg.OpenKey(base, subname) as sub:
                                name = registry_value(winreg, sub, 'DisplayName', '')
                                if (not isinstance(name, str) or not name.strip() or EXCLUDED.search(name)
                                        or registry_value(winreg, sub, 'SystemComponent', 0) == 1
                                        or registry_value(winreg, sub, 'ParentKeyName')
                                        or str(registry_value(winreg, sub, 'ReleaseType', '')).casefold() in {'update', 'hotfix', 'security update'}):
                                    continue
                                exe = registered_executable(name, registry_value(winreg, sub, 'DisplayIcon'), registry_value(winreg, sub, 'InstallLocation'))
                                if exe:
                                    found.append({'name': name.strip(), 'kind': 'file', 'target': str(exe)})
                        except (OSError, ValueError, TypeError):
                            continue
            except OSError:
                continue
    return found


def steam_launch_uri(appid):
    if not isinstance(appid, str) or not re.fullmatch(r'[1-9][0-9]{0,9}', appid):
        raise ValueError('Некорректный идентификатор игры Steam.')
    return 'steam://rungameid/' + appid

SPOKEN_TOKENS = {
    'ноль': '0', 'один': '1', 'одна': '1', 'два': '2', 'две': '2',
    'три': '3', 'четыре': '4', 'пять': '5', 'шесть': '6', 'семь': '7',
    'восемь': '8', 'девять': '9', 'десять': '10', 'одиннадцать': '11',
    'двенадцать': '12', 'тринадцать': '13', 'четырнадцать': '14',
    'пятнадцать': '15', 'шестнадцать': '16', 'семнадцать': '17',
    'восемнадцать': '18', 'девятнадцать': '19', 'двадцать': '20',
    'дота': 'dota', 'доту': 'dota', 'доты': 'dota',
    'дотой': 'dota', 'доте': 'dota',
}


# JARVIS_APP_NAMES_V1
# Normalize only application/catalog names, never whole commands or URLs.
_NUMBER_UNITS = dict(zip('ноль один два три четыре пять шесть семь восемь девять'.split(), range(10)))
_NUMBER_UNITS.update({'одна': 1, 'две': 2, 'нуль': 0})
_NUMBER_TENS = dict(zip('двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split(), range(20, 100, 10)))
_NUMBER_HUNDREDS = dict(zip('сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'.split(), range(100, 1000, 100)))


def _spoken_numbers(tokens):
    result = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        start = i
        total = 0
        if token in _NUMBER_UNITS and 1 <= _NUMBER_UNITS[token] <= 9 and i + 1 < len(tokens) and tokens[i+1] in {'тысяча', 'тысячи', 'тысяч'}:
            total = _NUMBER_UNITS[token] * 1000
            i += 2
        elif token == 'тысяча':
            total = 1000
            i += 1
        if i < len(tokens) and tokens[i] in _NUMBER_HUNDREDS:
            total += _NUMBER_HUNDREDS[tokens[i]]
            i += 1
        if i < len(tokens) and tokens[i] in _NUMBER_TENS:
            total += _NUMBER_TENS[tokens[i]]
            i += 1
            if i < len(tokens) and 1 <= _NUMBER_UNITS.get(tokens[i], 0) <= 9:
                total += _NUMBER_UNITS[tokens[i]]
                i += 1
        elif i < len(tokens) and tokens[i] in SPOKEN_TOKENS and SPOKEN_TOKENS[tokens[i]].isdigit() and int(SPOKEN_TOKENS[tokens[i]]) in range(10, 20):
            total += int(SPOKEN_TOKENS[tokens[i]])
            i += 1
        elif i > start and i < len(tokens) and tokens[i] in _NUMBER_UNITS:
            total += _NUMBER_UNITS[tokens[i]]
            i += 1
        if i > start:
            result.append(str(total))
        elif token in _NUMBER_UNITS:
            digits = []
            while i < len(tokens) and tokens[i] in _NUMBER_UNITS:
                digits.append(str(_NUMBER_UNITS[tokens[i]]))
                i += 1
            result.append(''.join(digits))
        else:
            result.append(SPOKEN_TOKENS.get(token, token))
            i += 1
    return result


def _name_tokens(name):
    name = re.sub(r'^(?:запустить|играть)\s+', '', name.casefold().strip().replace('ё', 'е'))
    name = re.sub(r'(?<=[a-zа-я])(?=\d)|(?<=\d)(?=[a-zа-я])', ' ', name)
    return ' '.join(_spoken_numbers(re.findall(r'[^\W_]+', name)))


# Curated variants. Apply only to complete names; preserve unknown versions.
_APP_VARIANTS = {
    'counter strike 2': ('counter-strike 2', 'cs2', 'кс два', 'кс го два', 'контр страйк два', 'каунтер страйк два', 'кантер страйк два'),
    'grand theft auto v': ('gta v', 'gta 5', 'гта 5', 'джи ти эй пять', 'гранд тефт авто пять', 'grand theft auto 5'),
    'grand theft auto iv': ('gta iv', 'gta 4', 'гта четыре', 'grand theft auto 4'),
    'red dead redemption 2': ('rdr2', 'рдр два', 'ред дед редемпшен два', 'ред дэд редэмпшн два', 'рэд дэд редемпшен 2', 'ред дед редемпшн 2'),
    'baldurs gate 3': ("baldur's gate 3", 'балдурс гейт три', 'балдурс гейт', 'балдур гейт три', 'балдурс гейт 3'),
    'hogwarts legacy': ('хогвартс легаси', 'хогвартс легэси', 'хогвартс'),
    'elden ring': ('элден ринг', 'элдэн ринг', 'елден ринг'),
    'helldivers 2': ('хеллдайверс два', 'хелдайверс два', 'хелл дайверс 2'),
    'the witcher 3 wild hunt': ('the witcher 3', 'witcher 3', 'ведьмак три', 'ведьмак 3', 'ведьмак дикая охота'),
    'skyrim': ('скайрим', 'скyrim', 'the elder scrolls v skyrim', 'скай рим'),
    'half life 2': ('half-life 2', 'халф лайф два', 'хаф лайф 2'),
    'valorant': ('валорант', 'валарант'),
    'fortnite': ('фортнайт', 'форт найт'),
    'apex legends': ('апекс', 'апекс легендс', 'апекс легенд'),
    'overwatch 2': ('овервотч два', 'овер вотч 2', 'овервач два'),
    'league of legends': ('лига легенд', 'лиг оф легендс', 'лол'),
    'rocket league': ('рокет лига', 'рокет лиг'),
    'the sims 4': ('симс четыре', 'симс 4', 'sims 4'),
    'forza horizon 5': ('форза хорайзон пять', 'форза хоризон пять', 'форза горизонт 5'),
    'call of duty': ('кол оф дьюти', 'колл оф дьюти', 'кал оф дьюти', 'колда'),
    'warframe': ('варфрейм', 'вар фрейм'),
    'genshin impact': ('геншин импакт', 'геншин', 'гэншин импакт'),
    'honkai star rail': ('хонкай стар рейл', 'хонкай стар реил'),
    'zenless zone zero': ('зенлес зон зеро', 'зенлесс зон зеро', 'ззз'),
    'stalker 2': ('сталкер два', 'сталкер 2', 's t a l k e r 2'),
    'escape from tarkov': ('тарков', 'эскейп фром тарков'),
    'world of tanks': ('ворлд оф танкс', 'мир танков', 'танки'),
    'world of warcraft': ('ворлд оф варкрафт', 'варкрафт', 'вов'),
    'opera gx': ('опера джи икс', 'опера гэ икс', 'опера г икс', 'опера гх', 'опера джикс'),
    'opera': ('опера',),
    'yandex browser': ('яндекс браузер', 'браузер яндекс'),
    'google chrome': ('google chrome', 'chrome', 'гугл хром', 'хром'),
    'microsoft edge': ('edge', 'эдж', 'майкрософт эдж'),
    'mozilla firefox': ('firefox', 'фаерфокс', 'файрфокс', 'мозилла'),
    'visual studio code': ('vs code', 'vscode', 'вс код', 'ви эс код', 'вижуал студио код'),
    'visual studio': ('вижуал студио', 'визуал студио'),
    'obs studio': ('obs', 'обс', 'обс студио', 'оу би эс'),
    'epic games launcher': ('epic games', 'эпик геймс', 'эпик геймс лаунчер', 'эпик геймс лончер'),
    'battle net': ('battlenet', 'battle.net', 'батл нет', 'батлнет', 'бателнет'),
    'gog galaxy': ('гог галакси', 'гог галакси лаунчер', 'гог'),
    'ubisoft connect': ('юбисофт коннект', 'убисофт коннект', 'юбисофт'),
    'ea app': ('еа апп', 'е а апп', 'и эй апп'),
    'discord': ('дискорд', 'дискор', 'дискорда'),
    'telegram desktop': ('telegram', 'телеграм', 'телеграмм', 'телеграм десктоп', 'телеграмм десктоп'),
    'steam': ('стим', 'стима'),
    'spotify': ('спотифай', 'споти фай'),
    'autocad': ('автокад', 'авто кад', 'ауто кад', 'autocad'),
    'blender': ('блендер', 'блэндер'),
    'adobe photoshop': ('photoshop', 'фотошоп', 'адоб фотошоп', 'адоби фотошоп'),
    'adobe premiere pro': ('premiere pro', 'премьер про', 'адоб премьер про'),
    'davinci resolve': ('да винчи резолв', 'давинчи резолв', 'давинчи'),
    'microsoft word': ('word', 'ворд', 'майкрософт ворд'),
    'microsoft excel': ('excel', 'эксель', 'эксэль', 'майкрософт эксель'),
    'microsoft powerpoint': ('powerpoint', 'пауэрпоинт', 'повер поинт'),
}
_CYBER_NAMES = ('cyberpunk', 'cyber punk', 'киберпанк', 'кибер панк', 'киберпанг', 'кибербанк', 'киберпунк', 'сайберпанк', 'сайбер панк', 'сайбэр панк', 'сайбар панк', 'сайдбар панк', 'сайдбарпанк', 'сайбер банк')
_CYBER_SUFFIXES = ('', '2077', 'две тысячи семьдесят семь', 'два ноль семь семь', 'двадцать семьдесят семь', 'две двадцать семь семь', 'два двадцать семь семь', 'две тысячи семь семь', 'двадцать семь семь', '20 77', '2 077', '2 20 7 7', '2 27 7')
_APP_VARIANTS['cyberpunk 2077'] = tuple((base + ' ' + suffix).strip() for base in _CYBER_NAMES for suffix in _CYBER_SUFFIXES)
_APP_ALIASES = {_name_tokens(alias): canonical for alias, canonical in ALIASES.items()}
for _canonical, _variants in _APP_VARIANTS.items():
    for _variant in (_canonical, *_variants):
        _APP_ALIASES[_name_tokens(_variant)] = _canonical


def _latin(name):
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(TRANSLIT.get(c, c) for c in name)).strip()


def key(name):
    name = _name_tokens(name)
    return _latin(_APP_ALIASES.get(name, name))


def _phonetic(text):
    text = re.sub(r'[^a-z0-9]', '', text)
    for a, b in (('sch', 'sh'), ('ph', 'f'), ('ck', 'k'), ('qu', 'kv'), ('th', 't'), ('w', 'v'), ('y', 'i')):
        text = text.replace(a, b)
    return re.sub(r'([a-z])\1+', r'\1', text)


_APP_PHONETICS = {}
for _variant, _canonical in _APP_ALIASES.items():
    _APP_PHONETICS.setdefault(_latin(_canonical), set()).add(_phonetic(_latin(_variant)))

def web_address(value):
    """Accept explicit HTTP(S) addresses; preserve URL paths and query case."""
    text = value.strip()
    text = re.sub(r'\s+точка\s+', '.', text, flags=re.I)
    text = re.sub(r'\s+(?:слэш|слеш)\s+', '/', text, flags=re.I)
    text = re.sub(r'\s*([./])\s*', r'\1', text)
    for russian, latin in [('ру', 'ru'), ('ком', 'com'), ('орг', 'org'), ('нет', 'net')]:
        text = re.sub(r'\.' + russian + r'(?=[:/\s?#]|$)', '.' + latin, text, flags=re.I)
    for spoken, written in [('гитхаб', 'github'), ('ютуб', 'youtube'), ('гугл', 'google'), ('яндекс', 'yandex')]:
        text = re.sub(r'^' + spoken + r'(?=\.)', written, text, flags=re.I)
    if any(c.isspace() for c in text) or any(c in text for c in '<>"\\'):
        return None
    if '://' not in text:
        if ':' in text.split('/')[0] and not re.search(r':\d+$', text.split('/')[0]):
            return None
        text = 'https://' + text
    try:
        parts = urlsplit(text)
        host = parts.hostname or ''
        if parts.scheme.lower() not in {'http', 'https'} or parts.username or parts.password:
            return None
        if not host or ('.' not in host and host != 'localhost'):
            return None
        if not all(re.fullmatch(r'[\w-]+', label, re.UNICODE) for label in host.split('.')):
            return None
        _ = parts.port
        return text
    except ValueError:
        return None


class AppCatalog:
    def __init__(self, custom_path=CUSTOM):
        self.custom_path = Path(custom_path)
        self.apps = []
        self.custom = []
        self.ready = False
        self.warning = ''
        self._refresh_lock = threading.Lock()
        try:
            data = json.loads(self.custom_path.read_text(encoding='utf-8'))
            self.custom = [x for x in data if isinstance(x, dict) and all(isinstance(x.get(k), str) for k in ('name', 'kind', 'target'))
                           and x['kind'] in {'file', 'url', 'appid', 'steam'} and (x['kind'] != 'steam' or re.fullmatch(r'[1-9][0-9]{0,9}', x['target']))]
        except (OSError, ValueError, TypeError):
            pass

    def refresh(self):
        with self._refresh_lock:
            return self._refresh()

    def _refresh(self):
        import winreg
        found = []
        warnings = []
        command = '[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress'
        powershell = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        try:
            result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', command],
                                    capture_output=True, encoding='utf-8', errors='replace', timeout=30,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
            data = json.loads(result.stdout.lstrip('\ufeff') or '[]')
            for row in ([data] if isinstance(data, dict) else data if isinstance(data, list) else []):
                if not isinstance(row, dict):
                    continue
                name, target = row.get('Name'), row.get('AppID')
                if not isinstance(name, str) or not isinstance(target, str):
                    continue
                name, target = name.strip(), target.strip()
                if not name or not target or EXCLUDED.search(name) or EXCLUDED.search(Path(target).name) or HELPER.search(name):
                    continue
                if Path(target).is_absolute():
                    if (Path(target).suffix.lower() not in {'.exe', '.lnk'} or not Path(target).is_file()
                            or (Path(target).suffix.lower() == '.exe' and not is_app_exe(Path(target)))):
                        continue
                    kind = 'file'
                else:
                    kind = 'appid'
                found.append({'name': name, 'kind': kind, 'target': target})
        except (OSError, ValueError, subprocess.SubprocessError):
            warnings.append('Список меню «Пуск» недоступен; используются ярлыки и реестр.')
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\App Paths', 0, winreg.KEY_READ | view) as base:
                        for i in range(winreg.QueryInfoKey(base)[0]):
                            name = winreg.EnumKey(base, i)
                            try:
                                with winreg.OpenKey(base, name) as sub:
                                    target = registry_path(registry_value(winreg, sub, ''))
                                if target and is_app_exe(target) and not EXCLUDED.search(name):
                                    found.append({'name': Path(name).stem, 'kind': 'file', 'target': str(target)})
                            except (OSError, TypeError):
                                continue
                except OSError:
                    continue
        try:
            found.extend(installed_registry_apps(winreg))
        except Exception:
            logging.exception('Installed program registry discovery failed')
            warnings.append('Не удалось полностью прочитать реестр установленных программ.')
        roots = []
        for field in ('APPDATA', 'PROGRAMDATA'):
            if os.environ.get(field):
                roots.append(Path(os.environ[field]) / 'Microsoft/Windows/Start Menu/Programs')
        for field in ('USERPROFILE', 'PUBLIC', 'OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
            if os.environ.get(field):
                roots.append(Path(os.environ[field]) / 'Desktop')
        # Also respect a desktop relocated through Windows' folder settings.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as base:
                desktop = registry_path(registry_value(winreg, base, 'Desktop'))
                if desktop and desktop.is_absolute():
                    roots.append(desktop)
        except OSError:
            pass
        for folder in dict.fromkeys(roots):
            if not folder.is_dir():
                continue
            try:
                for shortcut in folder.rglob('*.lnk'):
                    if not EXCLUDED.search(shortcut.stem) and not HELPER.search(shortcut.stem):
                        found.append({'name': shortcut.stem, 'kind': 'file', 'target': str(shortcut)})
            except OSError:
                continue
        try:
            games = steam_games(steam_roots(winreg))
        except Exception:
            logging.exception('Steam game discovery failed')
            warnings.append('Не удалось полностью прочитать библиотеки Steam.')
            games = []
        # Prefer native Steam launch for games with the same name as a shortcut.
        unique = {}
        for item in games + found:
            normalized = key(item['name'])
            if normalized:
                unique.setdefault(normalized, item)
        self.apps = sorted(unique.values(), key=lambda x: x['name'].casefold())
        self.warning = ' '.join(warnings)
        if self.warning:
            logging.warning(self.warning)
        self.ready = True
        return len(self.apps)

    def entries(self):
        # JARVIS_YANDEX_MUSIC_V2
        from jarvis_yandex_music import dedup_catalog
        return dedup_catalog(self.custom + self.apps)

    def find(self, query):
        wanted = key(query)
        if not wanted:
            return []
        items = self.entries()
        exact = [x for x in items if key(x['name']) == wanted]
        if exact:
            return exact[:1]  # Explicit custom names override automatic discovery.
        tokens = set(wanted.split())
        packed = wanted.replace(' ', '')
        matches = [x for x in items if len(packed) >= 4 and key(x['name']).replace(' ', '') == packed]
        if not matches:
            matches = [x for x in items if key(x['name']).startswith(wanted + ' ')]
        if not matches:
            matches = [x for x in items if tokens <= set(key(x['name']).split())]
        unique = {}
        for item in matches:
            unique.setdefault((item['kind'], item['target'].casefold()), item)
        return list(unique.values())

    def suggest_apps(self, query):
        # Suggestions only: approximate matches never trigger an action.
        from difflib import SequenceMatcher
        wanted = key(query)
        packed = _phonetic(wanted)
        if len(packed) < 5 or len(packed) > 100:
            return []
        numbers = re.findall(r'\d+', wanted)
        ranked = {}
        for item in self.entries():
            if item['kind'] not in {'file', 'appid', 'steam'}:
                continue
            candidate = key(item['name'])
            if not candidate or (numbers and re.findall(r'\d+', candidate) != numbers):
                continue
            other = _phonetic(candidate)
            if not other or len(other) > 160:
                continue
            score = max(SequenceMatcher(None, wanted, candidate, autojunk=False).ratio(),
                        SequenceMatcher(None, packed, other, autojunk=False).ratio())
            variants = _APP_PHONETICS.get(candidate, ())
            if variants:
                score = max(score, max(SequenceMatcher(None, packed, variant, autojunk=False).ratio()
                                       for variant in variants if variant))
            if score >= 0.73:
                identity = (item['kind'], item['target'].casefold())
                if identity not in ranked or score > ranked[identity][0]:
                    ranked[identity] = (score, item)
        return [item for _, item in sorted(ranked.values(), key=lambda row: (-row[0], row[1]['name'].casefold()))[:3]]

    def add(self, name, kind, target):
        name = name.strip()
        if not name:
            raise ValueError('Укажи имя для голосовой команды.')
        if kind == 'url':
            target = web_address(target)
            if not target:
                raise ValueError('Укажи полный веб-адрес страницы, начиная с https://.')
        elif kind == 'file':
            path = Path(target)
            if not path.is_file() or path.suffix.lower() not in {'.exe', '.lnk'}:
                raise ValueError('Выбери файл приложения или его ярлык.')
            target = str(path.resolve())
        elif kind in {'appid', 'steam'}:
            if kind == 'steam':
                steam_launch_uri(target)
            if not any(x['kind'] == kind and x['target'] == target for x in self.apps):
                raise ValueError('Выбери приложение из найденного списка.')
        else:
            raise ValueError('Неизвестный тип ярлыка.')
        updated = [x for x in self.custom if key(x['name']) != key(name)]
        updated.append({'name': name, 'kind': kind, 'target': target})
        temp = self.custom_path.with_suffix('.tmp')
        temp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.custom_path)
        self.custom = updated



# JARVIS_OPERA_GX_V1
# Only known website aliases or an explicit HTTP(S) address are opened directly.
# Unknown site names use the existing search route; application matches remain intact.
_WEB_GROUPS = {
    'https://www.youtube.com/': ('youtube', 'ютуб', 'ютюб', 'ю туб'),
    'https://www.google.com/': ('google', 'гугл', 'браузер'),
    'https://ya.ru/': ('yandex', 'яндекс'),
    'https://vk.com/': ('vk', 'вк', 'вконтакте', 'в контакте'),
    'https://github.com/': ('github', 'гитхаб', 'гит хаб'),
    'https://chatgpt.com/': ('chatgpt', 'chat gpt', 'чат гпт', 'чат джипити', 'чат джи пи ти', 'чат джипити'),
    'https://www.twitch.tv/': ('twitch', 'твич', 'твичь'),
    'https://www.reddit.com/': ('reddit', 'реддит', 'редит'),
    'https://ru.wikipedia.org/': ('wikipedia', 'википедия', 'вики'),
    'https://www.tiktok.com/': ('tiktok', 'тик ток', 'тикток'),
    'https://www.instagram.com/': ('instagram', 'инстаграм', 'инстаграмм'),
    'https://www.netflix.com/': ('netflix', 'нетфликс', 'нетфлекс'),
    'https://www.ozon.ru/': ('ozon', 'озон'),
    'https://www.wildberries.ru/': ('wildberries', 'вайлдберриз', 'вайлдберис'),
    'https://mail.google.com/': ('gmail', 'джимейл', 'джи мейл', 'гмейл'),
    'https://mail.ru/': ('mail ru', 'мейл ру', 'майл ру'),
    'https://web.telegram.org/': ('telegram web', 'телеграм веб', 'веб телеграм'),
    'https://discord.com/app': ('discord web', 'дискорд веб', 'веб дискорд'),
    'https://store.steampowered.com/': ('steam store', 'магазин стим', 'стим магазин'),
    'https://www.pornhub.com/': ('pornhub', 'porn hub', 'порнхаб', 'порн хаб', 'порнохаб', 'порно хаб', 'порнхуб', 'порн хуб'),
}


def _web_key(value):
    return re.sub(r'[^\w]+', '', value.casefold().replace('ё', 'е'), flags=re.UNICODE).replace('_', '')


_WEB_ALIASES = {_web_key(alias): url for url, aliases in _WEB_GROUPS.items() for alias in aliases}


def named_website(value):
    return _WEB_ALIASES.get(_web_key(value)) or SITES.get(value.casefold().strip())


def explicit_website(value):
    return named_website(value) or {
        'telegram': 'https://web.telegram.org/', 'телеграм': 'https://web.telegram.org/',
        'discord': 'https://discord.com/app', 'дискорд': 'https://discord.com/app',
        'steam': 'https://store.steampowered.com/', 'стим': 'https://store.steampowered.com/',
    }.get(_web_key(value))


def spoken_website_address(value):
    if value.isascii() and not any(c.isspace() for c in value):
        return None  # Preserve exact explicitly typed URLs.
    match = re.fullmatch(r'(.+?)(?:\s+точка\s+|\s*\.\s*)(ком|com|ру|ru|орг|org|нет|net|тв|tv)', value, re.I)
    if not match:
        return None
    known = named_website(match.group(1))
    suffix = {'ком': 'com', 'ру': 'ru', 'орг': 'org', 'нет': 'net', 'тв': 'tv'}.get(match.group(2).lower(), match.group(2).lower())
    if known and urlsplit(known).hostname.rsplit('.', 1)[-1] == suffix:
        return known
    return None


def _browser_target(target):
    # Normalize only explicit references to a browser, not app names.
    browser = r'(?:опер[еуыа](?:\s+(?:gx|джи\s*икс|гэ\s*икс|г\s*икс))?|opera(?:\s*gx)?|браузере(?:\s+opera\s*gx)?)'
    target = target.strip()
    prefix = re.match(r'^(?:(?:новую\s+)?вкладку(?:\s+с\s+сайтом)?\s+|в\s+' + browser + r'\s+)(.+)$', target, re.I)
    if prefix:
        target = prefix.group(1).strip()
        if not re.match(r'^(?:сайт|страницу|в браузере)\s+', target, re.I):
            target = 'сайт ' + target
    suffix = re.fullmatch(r'(.+?)\s+в\s+' + browser, target, re.I)
    if suffix:
        target = suffix.group(1).strip()
        if not re.match(r'^(?:сайт|страницу|в браузере)\s+', target, re.I):
            target = 'сайт ' + target
    return target


def find_opera_gx():
    # Explicit override is for nonstandard install locations. Never use voice
    # input, a guessed path, PATH search, or shell commands as an executable.
    override = os.environ.get('JARVIS_OPERA_GX_EXE', '').strip().strip('"')
    if override:
        path = Path(os.path.expandvars(override))
        if path.is_absolute() and path.name.casefold() in {'launcher.exe', 'opera.exe'} and path.is_file():
            return path
        raise FileNotFoundError('Проверь путь JARVIS_OPERA_GX_EXE к Opera GX.')
    roots = []
    for var, child in (('LOCALAPPDATA', 'Programs/Opera GX'), ('LOCALAPPDATA', 'Opera GX'),
                       ('ProgramFiles', 'Opera GX'), ('ProgramFiles(x86)', 'Opera GX'),
                       ('ProgramW6432', 'Opera GX')):
        if os.environ.get(var):
            roots.append(Path(os.environ[var]) / child)
    # Registry is read-only, restricted to entries explicitly named Opera GX.
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\Uninstall', 0, winreg.KEY_READ | view) as parent:
                        for i in range(winreg.QueryInfoKey(parent)[0]):
                            try:
                                with winreg.OpenKey(parent, winreg.EnumKey(parent, i)) as entry:
                                    name = registry_value(winreg, entry, 'DisplayName', '')
                                    if not isinstance(name, str) or not re.match(r'^Opera GX(?:\s|$)', name, re.I):
                                        continue
                                    location = registry_value(winreg, entry, 'InstallLocation', '')
                                    if isinstance(location, str) and location.strip():
                                        roots.append(Path(os.path.expandvars(location.strip().strip('"'))))
                                    icon = registry_path(registry_value(winreg, entry, 'DisplayIcon', ''))
                                    if icon and icon.name.casefold() in {'launcher.exe', 'opera.exe'}:
                                        roots.append(icon.parent)
                            except OSError:
                                continue
                except OSError:
                    continue
    except ImportError:
        pass
    for root in roots:
        if not root.is_absolute():
            continue
        for exe in ('launcher.exe', 'opera.exe'):
            path = root / exe
            if path.is_file():
                return path
    raise FileNotFoundError('Opera GX не найдена. Укажи путь JARVIS_OPERA_GX_EXE к launcher.exe или opera.exe.')


def open_in_opera_gx(target):
    url = web_address(target)
    if not url or any(ord(c) < 32 or ord(c) == 127 for c in target):
        raise ValueError('Неподдерживаемый адрес страницы.')
    executable = find_opera_gx()
    # Pass one URL argument, no shell and no --new-window or private profile.
    # Opera normally opens a new tab in the current session.
    subprocess.Popen([str(executable), url], shell=False)


def resolve_open(target, catalog=None):
    target = re.sub(r'\s+пожалуйста$', '', target.strip(), flags=re.I)
    target = _browser_target(target)
    website = re.match(r'^(?:страницу в браузере|в браузере|страницу|сайт)\s+(.+)$', target, re.I)
    app_only = re.match(r'^(?:приложение|программу|игру)\s+(.+)$', target, re.I)
    name = (website or app_only).group(1).strip() if website or app_only else target
    address = spoken_website_address(name) or web_address(name)
    if address and not app_only:
        return 'Открываю страницу в браузере.', ('url', address)
    matches = catalog.find(name) if catalog else []
    if website:
        custom_sites = [x for x in matches if x['kind'] == 'url']
        url = custom_sites[0]['target'] if len(custom_sites) == 1 else explicit_website(name)
        if url:
            return f'Открываю {name} в браузере.', ('url', url)
        return f'Ищу страницу «{name}» в браузере.', ('url', 'https://www.google.com/search?q=' + quote_plus(name))
    if not app_only and any(x['kind'] == 'url' for x in matches if key(x['name']) == key(name)):
        item = next(x for x in matches if x['kind'] == 'url' and key(x['name']) == key(name))
        return f"Открываю {item['name']}.", ('url', item['target'])
    if not app_only and named_website(name):
        return f'Открываю {name}.', ('url', named_website(name))
    if app_only:
        matches = [x for x in matches if x['kind'] != 'url']
    if len(matches) == 1:
        item = matches[0]
        return f"Открываю {item['name']}.", (item['kind'], item['target'])
    if len(matches) > 1:
        names = ', '.join(x['name'] for x in matches[:3])
        return f'Есть несколько вариантов: {names}. Назови программу точнее или выбери её в списке приложений.', None
    if catalog is not None and not catalog.ready:
        return 'Ещё загружаю список приложений. Повтори команду через несколько секунд.', None
    if catalog is not None and hasattr(catalog, 'suggest_apps'):
        suggestions = catalog.suggest_apps(name)
        if suggestions:
            names = ', '.join(x['name'] for x in suggestions)
            return f'Возможно, ты имеешь в виду: {names}. Назови точнее или выбери в списке приложений.', None
    return 'Не нашёл приложение. Обнови список в разделе «Приложения и сайты» или добавь ярлык вручную.', None
