"""Dota command parsing, independent of screen-control implementation."""
from __future__ import annotations
import json
from pathlib import Path
import re

ROLE_WORDS = {
    'один': '1', 'одна': '1', 'одну': '1', 'первый': '1', 'первая': '1', 'первую': '1', 'первой': '1', 'керри': '1',
    'два': '2', 'две': '2', 'второй': '2', 'вторая': '2', 'вторую': '2', 'мид': '2',
    'три': '3', 'третьи': '3', 'третий': '3', 'третья': '3', 'третью': '3', 'третьей': '3', 'оффлейн': '3',
    'четыре': '4', 'четвертый': '4', 'четвертая': '4', 'четвертую': '4', 'четвертой': '4',
    'пять': '5', 'пятый': '5', 'пятая': '5', 'пятую': '5', 'пятой': '5',
    'раз': '1', 'раза': '1', 'два': '2', 'две': '2', 'три': '3',
}
HERO_ALIASES = {
    'пудж': 'Pudge', 'пуджа': 'Pudge', 'пудге': 'Pudge', 'под же': 'Pudge', 'пудже': 'Pudge',
    'акс': 'Axe', 'акса': 'Axe', 'лину': 'Lina', 'лина': 'Lina',
    'снайпер': 'Sniper', 'снайпера': 'Sniper', 'джагер': 'Juggernaut', 'джага': 'Juggernaut', 'джагу': 'Juggernaut',
    'джаггера': 'Juggernaut', 'джаггернаут': 'Juggernaut', 'джаггернаута': 'Juggernaut',
    'антимаг': 'Anti-Mage', 'антимага': 'Anti-Mage', 'инвокер': 'Invoker',
    'инвокера': 'Invoker', 'сф': 'Shadow Fiend', 'эс эф': 'Shadow Fiend',
    'шадоу финд': 'Shadow Fiend', 'дровка': 'Drow Ranger', 'дровку': 'Drow Ranger',
    'фантомка': 'Phantom Assassin', 'фантомку': 'Phantom Assassin',
    'цм': 'Crystal Maiden', 'цмку': 'Crystal Maiden', 'кристал мейден': 'Crystal Maiden',
    'лион': 'Lion', 'лиона': 'Lion', 'шаман': 'Shadow Shaman', 'шамана': 'Shadow Shaman',
    'зевс': 'Zeus', 'зевса': 'Zeus', 'спектра': 'Spectre', 'спектру': 'Spectre',
    'сларк': 'Slark', 'сларка': 'Slark', 'слардар': 'Slardar', 'слардара': 'Slardar',
    'тайдхантер': 'Tidehunter', 'тайдхантера': 'Tidehunter', 'тайда': 'Tidehunter', 'тайд': 'Tidehunter',
    'магнус': 'Magnus', 'марса': 'Mars', 'марс': 'Mars',
    'рубик': 'Rubick', 'рубика': 'Rubick', 'шейкер': 'Earthshaker',
    'виндраннер': 'Windranger', 'винд': 'Windranger', 'снайп': 'Sniper',
    'урса': 'Ursa', 'урсу': 'Ursa', 'вайпер': 'Viper', 'вайпера': 'Viper',
    'веник': 'Venomancer', 'веномансер': 'Venomancer', 'титан': 'Elder Titan',
    'кунка': 'Kunkka', 'кунку': 'Kunkka', 'топиас': 'Tidehunter',
    'лешрак': 'Leshrac', 'лешрака': 'Leshrac', 'тракса': 'Drow Ranger',
    'войд': 'Faceless Void', 'войда': 'Faceless Void', 'вк': 'Wraith King',
    'рейс кинг': 'Wraith King', 'врайс кинг': 'Wraith King',
    'тролль': 'Troll Warlord', 'тролля': 'Troll Warlord',
    'марси': 'Marci', 'муэрта': 'Muerta', 'муэрту': 'Muerta',
    'кез': 'Kez', 'кеза': 'Kez', 'рингмастер': 'Ringmaster',
}


def normalize(text):
    text = re.sub(r'[^\w]+', ' ', text.lower().replace('ё', 'е')).strip()
    # Common Vosk misrecognition/typing errors for the Russian word "роль".
    text = re.sub(r'\bро[ьъ]{1,3}\b', 'роль', text)
    text = re.sub(r'\bрол\b', 'роль', text)
    return text


def parse_roles(text):
    normalized = normalize(text)
    words = [ROLE_WORDS.get(word, word) for word in normalized.split()]
    numeric = [int(word) for word in words if word.isdigit()]
    if not numeric or any(number not in range(1, 6) for number in numeric):
        raise ValueError('Назови роли от одного до пяти.')
    filler = {'роль', 'роли', 'ролях', 'ролями', 'позиция', 'позиции', 'позициях', 'позицию',
              'и', 'или', 'на', 'с', 'номер', 'номера', 'только', 'выбери', 'поставь',
              'поставь', 'поставить', 'ставь', 'установи', 'установить', 'назначь',
              'назначить', 'выставь', 'выставить', 'запомни', 'выбрать', 'играю',
              'мне', 'пожалуйста', 'нужны', 'нужные', 'для', 'в', 'во', 'игре',
              'игру', 'рейтинговой', 'рейтинговую', 'дота', 'доте', 'матч'}
    if any(not word.isdigit() and word not in filler for word in words):
        raise ValueError('Не удалось однозначно разобрать роли. Назови их номерами от одного до пяти.')
    return tuple(sorted(set(numeric)))


def parse_roles_from_speech(text):
    """Extract role numbers while tolerating filler words from Vosk."""
    normalized = normalize(text)
    values = []
    invalid = []
    for word in normalized.split():
        mapped = ROLE_WORDS.get(word, word)
        if mapped.isdigit() and len(mapped) > 1 and len(mapped) <= 5 and all(char in '12345' for char in mapped):
            values.extend(int(char) for char in mapped)
            continue
        if mapped.isdigit():
            number = int(mapped)
            if number in range(1, 6):
                values.append(number)
            else:
                invalid.append(number)
    if invalid:
        raise ValueError('Назови роли от одного до пяти.')
    if not values:
        raise ValueError('Назови роли от одного до пяти.')
    return tuple(sorted(set(values)))


def parse_role_command(text):
    """Accept natural and slightly noisy speech variants for role commands."""
    intent = re.search(
        r'\b(?:выб\w*|постав\w*|став\w*|установ\w*|назнач\w*|выстав\w*|запомн\w*)\b', text,
    )
    noun = re.search(r'\b(?:рол\w*|позици\w*)\b', text)
    words = normalize(text).split()
    has_role_word = any(word in ROLE_WORDS or word.isdigit() for word in words)
    if (not intent and not noun) or (not noun and not has_role_word) or (noun and intent and noun.start() < intent.start()):
        return None
    tail = text[noun.end():].strip() if noun else text[intent.end():].strip()
    if not tail:
        raise ValueError('Назови роли от одного до пяти.')
    return {'action': 'set_roles', 'roles': parse_roles_from_speech(tail)}


def resolve_hero(name, heroes):
    name = normalize(name)
    canonical = HERO_ALIASES.get(name, name)
    matches = [hero for hero in heroes if normalize(hero['name_english_loc']) == normalize(canonical)]
    return matches[0] if len(matches) == 1 else None


def parse_draft_heroes(text, heroes):
    parts = [part.strip() for part in re.split(r'\s+(?:и|или)\s+|[,;]', text) if part.strip()]
    if not parts:
        raise ValueError('Назови хотя бы одного героя противника.')
    output = []
    for part in parts:
        hero = resolve_hero(part, heroes)
        if hero is None:
            raise ValueError(f'Не узнал героя «{part}». Назови его полное имя.')
        if hero['name_english_loc'] not in output:
            output.append(hero['name_english_loc'])
    return output


def parse_draft_command(text, heroes):
    mode = 'ranked'
    if re.search(r'(?:капитанск|captains?\s*mode|captains?)', text):
        mode = 'captains'
        text = re.sub(r'\b(?:в\s+)?(?:капитанском\s+режиме|captains?\s*mode|captains?)\b', ' ', text)
    positions = None
    position_match = re.search(r'\b(?:на\s+)?(?:позици(?:и|ях)|рол(?:и|ях))\s+(.+)$', text)
    if position_match:
        positions = parse_roles(position_match.group(1))
        text = text[:position_match.start()].strip()
    match = re.fullmatch(r'(?:проанализируй|анализируй|разбери|оцени|посмотри)\s+(.+)', text)
    if not match:
        return None
    enemy_text = match.group(1).strip()
    enemy_text = re.sub(r'^(?:пик|пики)\s+', '', enemy_text, count=1)
    enemy_text = re.sub(
        r'^(?:противника|врага|соперника|вражеский|вражеского|вражескую)(?:\s+|$)',
        '', enemy_text, count=1,
    ).strip()
    enemy_text = re.sub(r'^(?:пик|пики)\s+', '', enemy_text, count=1)
    if not enemy_text:
        return {
            'action': 'analyze_draft_request',
            'mode': mode,
            'positions': positions or (1, 2, 3, 4, 5),
        }
    return {
        'action': 'analyze_draft',
        'mode': mode,
        'enemy_picks': parse_draft_heroes(enemy_text, heroes),
        'positions': positions or (1, 2, 3, 4, 5),
    }


def parse_dota_command(text, heroes):
    text = normalize(text)
    text = re.sub(r'^(?:джарвис|джар вис|джервис|jarvis)\s+', '', text)
    text = re.sub(r'\b(?:авто|афто|афта)\s*принят[а-я]*\b', 'автопринятие', text)
    if text in {'отмени поиск', 'отмени поиск игры', 'останови поиск', 'стоп поиск'}:
        return {'action': 'cancel_search'}
    if text in {'отключи автопринятие', 'выключи автопринятие', 'не принимай игру'}:
        return {'action': 'disable_auto_accept'}
    if text in {'включи автопринятие', 'автоматически принимай игру', 'принимай игру автоматически'}:
        return {'action': 'enable_auto_accept', 'timeout_seconds': 1200}
    if re.match(r'^(?:проанализируй|анализируй|разбери|оцени|посмотри)\s+(?:пик|пики)\b', text):
        draft = parse_draft_command(text, heroes)
        if draft is not None:
            return draft
    # Match the entire combined instruction, including the search verb.
    # Never infer a search merely from numbers or an unrelated mention of a game.
    role_start = re.fullmatch(
        r'(?:выбери|поставь|поставлю|ставь|установи|назначь|выставь)\s+(?:мне\s+)?'
        r'(?:(?:роли|роль|позиции|позицию)\s+(.+?)|(.+?)\s+(?:роль|позицию))'
        r'\s+(?:и\s+)?(?:запусти|запущу|начни|начинай|найди|ищи)\s+(?:(?:поиск)(?:\s+(?:игры|матча))?|(?:рейтинговую\s+)?(?:игру|матч))',
        text,
    )
    if role_start:
        roles_text = role_start.group(1) or role_start.group(2)
        roles_text = re.sub(r'\b(?:э|эм|ну)\b', ' ', roles_text)
        roles_text = re.sub(r'^\s*и\s+', '', roles_text)
        return {'action': 'find_match', 'mode': 'ranked_all_pick', 'roles': parse_roles(roles_text), 'auto_accept': False}
    if re.fullmatch(r'(?:запусти|начни|начинай)\s+(?:поиск(?:\s+(?:игры|матча))?|игру|матч)', text):
        return {'action': 'find_match', 'mode': 'ranked_all_pick', 'roles': None, 'auto_accept': False}
    if re.match(r'^(?:выбери|поставь|поставлю|ставь|установи|назначь|выставь)\b', text) and re.search(r'\b(?:роли|роль|позиции|позицию)\b', text) and re.search(r'\b(?:запуст\w*|запущ\w*|начни|найди|ищи|не)\b', text):
        raise ValueError('Не удалось однозначно разобрать выбор ролей и поиск. Повтори команду целиком.')
    ordinal = re.fullmatch(r'(?:выбери|поставь|ставь|установи|назначь|выставь)\s+(?:мне\s+)?(.+?)\s+(?:роль|позицию)', text)
    if ordinal:
        return {'action': 'set_roles', 'roles': parse_roles(ordinal.group(1))}
    search = re.fullmatch(r'(?:найди|начни искать|ищи) (?:рейтинговую )?(?:игру|матч)(?: (.+))?', text)
    if search:
        return {'action': 'find_match', 'mode': 'ranked_all_pick', 'roles': parse_roles(search.group(1)) if search.group(1) else None, 'auto_accept': False}
    role_command = parse_role_command(text)
    if role_command is not None:
        return role_command
    pick = re.fullmatch(r'(?:пикни|пик|выбери|выбери героя|выбери персонажа|пикни героя|поставь героя) (?:героя|персонажа)?\s*(.+)', text)
    if pick:
        hero_name = re.sub(r'^героя ', '', pick.group(1))
        hero = resolve_hero(hero_name, heroes)
        if hero is None:
            raise ValueError('Не узнал героя. Назови его полное имя.')
        return {'action': 'pick_hero', 'hero_id': hero['id'], 'hero_name': hero['name_english_loc'], 'internal_name': hero['name']}
    roles = re.fullmatch(
        r'(?:выбери|поставь|установи|назначь|выставь|запомни)\s+'
        r'(?:мне\s+)?(?:роли|роль|позиции|позицию)\s+(.+)', text,
    )
    if roles:
        return {'action': 'set_roles', 'roles': parse_roles(roles.group(1))}
    return None


