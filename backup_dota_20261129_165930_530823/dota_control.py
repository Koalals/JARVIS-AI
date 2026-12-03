"""Bounded, cancellable Dota menu workflows; inactive until a voice command."""
from __future__ import annotations
import json
import logging
import re
from pathlib import Path
import subprocess
import threading
import time
import urllib.request
from PIL import Image, ImageChops, ImageStat
from dota_desktop import DotaDesktop, DotaError
from dota_vision import find_label, role_panel, role_selection_notice, accept_button, portrait_location, normalized

DATA = Path(__file__).resolve().parent / 'dota'
HEROES = json.loads((DATA/'heroes.json').read_text(encoding='utf-8'))


class DotaController:
    def __init__(self, notify, desktop=None, settings_path=None):
        self.desktop = desktop or DotaDesktop()
        self.notify = notify
        self.path = Path(settings_path) if settings_path else DATA/'settings.json'
        self.roles = ()
        try:
            candidate = json.loads(self.path.read_text(encoding='utf-8')).get('roles', [])
            if candidate and all(type(x) is int and x in range(1,6) for x in candidate):
                self.roles = tuple(sorted(set(candidate)))
        except (OSError, ValueError, TypeError):
            pass
        self.closed = threading.Event()
        self.job_cancel = threading.Event()
        self.accept_cancel = threading.Event()
        self.accept_cancel.set()
        self.lock = threading.Lock()

    def handle(self, command):
        action = command['action']
        if action == 'analyze_draft':
            return self.analyze_draft(command)
        if action == 'analyze_draft_request':
            positions = ', '.join(map(str, command.get('positions', (1, 2, 3, 4, 5))))
            return f'Назови героев вражеского пика через «и». Например: «проанализируй пик врага акс и пуджа на позициях {positions}».'
        if action == 'disable_auto_accept':
            self.accept_cancel.set()
            return 'Автопринятие отключено. Если поиск уже идёт, он продолжается в Dota.'
        if action == 'enable_auto_accept':
            self.arm_accept(command.get('timeout_seconds', 1200))
            return 'Автопринятие включено на двадцать минут. Оставь Dota на экране.'
        if action == 'cancel_search':
            self.accept_cancel.set()
            self.start_job(self.cancel_search)
            return 'Останавливаю поиск и отключаю автопринятие.'
        if action in {'find_match','set_roles'}:
            roles = command.get('roles') or self.roles
            if not roles:
                return 'Сначала назови роли. Например: выбери роли один и пять.'
            self.accept_cancel.set()
            self.start_job(lambda stop: self.configure_and_search(tuple(roles), action == 'find_match', stop))
            return 'Выполняю.'
        if action == 'pick_hero':
            self.start_job(lambda stop: self.pick_hero(command, stop))
            return 'Выполняю.'
        raise DotaError('Неизвестная команда Dota.')

    def analyze_draft(self, command):
        candidates = [
            DATA.parent / "JarvisDraft.exe",
            DATA.parent.parent / 'JarvisRust' / 'JarvisDraft.exe',
            DATA.parent.parent / 'JarvisRust' / 'target' / 'release' / 'jarvis-draft.exe',
        ]
        executable = next((path for path in candidates if path.is_file()), None)
        if executable is None:
            raise DotaError('Rust-анализатор не найден. Собери JarvisRust и повтори команду.')
        payload = {
            'mode': command.get('mode', 'ranked'),
            'enemy_picks': command.get('enemy_picks', []),
            'enemy_bans': command.get('enemy_bans', []),
            'ally_picks': command.get('ally_picks', []),
            'ally_bans': command.get('ally_bans', []),
            'positions': command.get('positions', [1, 2, 3, 4, 5]),
        }
        try:
            completed = subprocess.run(
                [str(executable), '--stdin', '--json'],
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                capture_output=True,
                timeout=8,
                check=False,
            )
            if completed.returncode != 0:
                raise DotaError(completed.stderr.strip() or 'Rust-анализатор вернул ошибку.')
            result = json.loads(completed.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            raise DotaError(f'Не удалось запустить Rust-анализатор: {exc}') from exc
        mode_name = 'рейтинговой игры' if result.get('mode') == 'ranked' else 'Captains Mode'
        sections = []
        for position, choices in result.get('positions', {}).items():
            names = [choice['hero'] for choice in choices[:3]]
            if names:
                sections.append(f'позиция {position}: {", ".join(names)}')
        if not sections:
            raise DotaError('Не удалось получить рекомендации по указанным позициям.')
        return f'Анализ для {mode_name}. ' + '; '.join(sections) + '.'

    def start_job(self, operation):
        self.job_cancel.set()
        stop = self.job_cancel = threading.Event()
        def run():
            try:
                with self.lock:
                    self.check(stop)
                    result = operation(stop)
                    if isinstance(result, str) and result:
                        self.notify(result)
            except DotaError as exc:
                if not stop.is_set() and not self.closed.is_set():
                    self.notify(str(exc))
            except Exception:
                logging.exception('Dota menu command failed')
                if not stop.is_set() and not self.closed.is_set():
                    self.notify('Не удалось выполнить действие в Dota. Повтори команду из нужного экрана игры.')
        threading.Thread(target=run, daemon=True).start()

    def check(self, stop):
        if stop.is_set() or self.closed.is_set():
            raise DotaError('Действие отменено.')

    def click(self, frame, point, stop):
        self.check(stop)
        self.desktop.click(frame, point)
        stop.wait(.3)
        self.check(stop)

    def ensure_panel(self, stop, require_search=False):
        launched = not self.desktop.window()
        # A command must fail quickly when Dota is not ready. The caller has
        # already received the spoken acknowledgement; do not leave it in a
        # silent wait while Steam or OCR is unavailable.
        deadline = time.monotonic() + (90 if launched else 15)
        if launched:
            self.desktop.launch()
            while not self.desktop.window() and time.monotonic()<deadline:
                self.check(stop)
                stop.wait(1)
        self.check(stop)
        self.desktop.activate()
        if launched:
            deadline = max(deadline, time.monotonic()+15)
        previous = None
        transitions = 0
        while time.monotonic() < deadline and transitions < 5:
            self.check(stop)
            try:
                frame = self.desktop.snapshot()
            except DotaError:
                stop.wait(1)
                continue
            if self.searching(frame) or accept_button(frame.image, frame.labels):
                raise DotaError('Поиск уже идёт или матч найден. Сначала заверши текущий поиск.')
            notice = role_selection_notice(frame.labels)
            # A zero-token warning blocks matchmaking, but it must not block
            # the separate command that only changes the selected roles.
            if notice and (require_search or not notice.startswith('В Dota закончились жетоны.')):
                raise DotaError(notice)
            panel = role_panel(frame.image, frame.labels)
            if panel:
                return frame, panel
            if find_label(frame.labels, ['ВЫБЕРИТЕ РОЛЬ','ВЫБЕРИТЕ РОЛИ','SELECT ROLE','SELECT ROLES']):
                raise DotaError('Рейтинговое меню открыто, но не удалось уверенно прочитать все галочки. Поиск не запускаю.')
            ranked = find_label(frame.labels, ['РЕЙТИНГОВАЯ ИГРА','РЕЙТИНГОВЫЙ','RANKED','RANKED MATCH'])
            play = find_label(frame.labels, ['ИГРАТЬ В DOTA','ИГРАТЬ','PLAY DOTA'], (.55,.6,1,1), frame.image.size)
            button = ranked or play
            if not button:
                stop.wait(.5)
                continue
            if previous == (button.text,button.center):
                break
            previous = (button.text,button.center)
            self.click(frame, button.center, stop)
            transitions += 1
        raise DotaError('Открой панель «Рейтинговая игра» и повтори команду.')

    def configure_and_search(self, desired, search, stop):
        if not desired or any(type(role) is not int or role not in range(1,6) for role in desired):
            raise DotaError('Назови позиции от одного до пяти.')
        frame, panel = self.ensure_panel(stop, require_search=search)
        for _ in range(8):
            self.check(stop)
            if panel['automatic']['selected']:
                point = panel['automatic']['center']
            else:
                # Enable wanted roles first, avoiding an intermediate empty selection.
                mismatched = [role for role,state in panel['roles'].items() if role in desired and not state['selected']]
                mismatched += [role for role,state in panel['roles'].items() if role not in desired and state['selected']]
                if not mismatched:
                    break
                point = panel['roles'][mismatched[0]]['center']
            self.click(frame, point, stop)
            frame = self.desktop.snapshot()
            panel = role_panel(frame.image, frame.labels)
            if not panel:
                raise DotaError('Панель ролей изменилась. Поиск не запускаю.')
        else:
            raise DotaError('Не удалось подтвердить выбранные роли. Поиск не запускаю.')
        chosen = {role for role,state in panel['roles'].items() if state['selected']}
        if chosen != set(desired) or panel['automatic']['selected']:
            raise DotaError('Выбранные роли не совпадают с командой. Поиск не запускаю.')
        self.roles = tuple(desired)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'roles': self.roles}), encoding='utf-8')
        temporary.replace(self.path)
        if not search:
            return 'Выбраны позиции: ' + ', '.join(map(str, desired)) + '.'
        notice = role_selection_notice(frame.labels)
        if notice:
            raise DotaError(notice)
        button = find_label(frame.labels, ['НАЙТИ ИГРУ','НАЙТИ МАТЧ','НАЧАТЬ ПОИСК','FIND MATCH'], (.45,.5,1,1), frame.image.size)
        if not button:
            raise DotaError('Роли выбраны, но кнопку поиска не удалось распознать.')
        self.click(frame, button.center, stop)
        for _ in range(15):
            self.check(stop)
            frame = self.desktop.snapshot()
            if self.searching(frame) or accept_button(frame.image,frame.labels):
                return 'Рейтинговый поиск запущен. Позиции: ' + ', '.join(map(str, desired)) + '. Прими матч самостоятельно.'
            stop.wait(.5)
        raise DotaError('Не вижу подтверждения поиска. Проверь доступность рейтинга и жетонов ролей.')

    @staticmethod
    def searching(frame):
        return any(re.fullmatch(r'(?:поиск игры|поиск матча|отменить поиск|остановить поиск|cancel search|finding match)(?: [0-9 ]+)?', normalized(label.text)) for label in frame.labels)

    def cancel_search(self, stop):
        self.desktop.activate()
        frame = self.desktop.snapshot()
        button = find_label(frame.labels, ['ОТМЕНИТЬ ПОИСК','ОСТАНОВИТЬ ПОИСК','CANCEL SEARCH','ОТМЕНА'], (.45,.45,1,1), frame.image.size)
        if not button or not self.searching(frame):
            raise DotaError('Автопринятие выключено. Кнопку отмены поиска не вижу; если поиск идёт, отмени его в Dota.')
        self.click(frame, button.center, stop)
        check = self.desktop.snapshot()
        if self.searching(check):
            raise DotaError('Не удалось подтвердить отмену. Проверь поиск в Dota.')
        self.notify('Поиск отменён.')

    def arm_accept(self, seconds):
        self.accept_cancel.set()
        stop = self.accept_cancel = threading.Event()
        threading.Thread(target=self.watch_accept, args=(stop, min(seconds,1200)), daemon=True).start()

    def watch_accept(self, stop, seconds):
        deadline = time.monotonic()+seconds
        stable = None
        clicked = False
        try:
            while time.monotonic()<deadline and not stop.wait(.7) and not self.closed.is_set():
                with self.lock:
                    self.check(stop)
                    try:
                        frame = self.desktop.snapshot()
                    except DotaError:
                        stable = None
                        continue
                    if find_label(frame.labels,['ВЫБОР ГЕРОЯ','ВЫБЕРИТЕ ГЕРОЯ','HERO SELECTION','SELECT YOUR HERO']):
                        self.notify('Начался выбор героя. Автопринятие выключено.')
                        return
                    button = accept_button(frame.image,frame.labels)
                    if not button:
                        stable = None
                        clicked = False
                        continue
                    if clicked:
                        continue
                    if stable is not None and abs(stable[0]-button.center[0])+abs(stable[1]-button.center[1]) < 16:
                        self.click(frame,button.center,stop)
                        clicked = True
                        for _ in range(5):
                            self.check(stop)
                            check = self.desktop.snapshot()
                            if accept_button(check.image, check.labels) is None:
                                self.notify('Принятие отправлено. Автопринятие для этого поиска выключено.')
                                return
                            stop.wait(.3)
                        self.notify('Нажала кнопку, но не вижу подтверждения принятия. Проверь Dota.')
                        return
                    stable = button.center
            if not stop.is_set() and not self.closed.is_set():
                self.notify('Двадцать минут истекли. Автопринятие выключено.')
        except DotaError as exc:
            if not stop.is_set() and not self.closed.is_set():
                self.notify(str(exc))
        except Exception:
            self.notify('Автопринятие остановлено из-за ошибки распознавания.')
        finally:
            stop.set()

    def pick_hero(self, hero, stop):
        self.desktop.activate()
        frame = self.desktop.snapshot()
        stage = find_label(frame.labels,['ВЫБОР ГЕРОЯ','ВЫБЕРИТЕ ГЕРОЯ','HERO SELECTION','SELECT YOUR HERO','СЛУЧАЙНЫЙ ГЕРОЙ','RANDOM HERO'])
        if not stage:
            raise DotaError('Не вижу этап выбора героя. Повтори команду на экране пика.')
        portrait_dir = DATA/'portraits'
        portrait_dir.mkdir(exist_ok=True)
        slug = hero['internal_name'].removeprefix('npc_dota_hero_')
        if not slug.replace('_','').isalnum():
            raise DotaError('Некорректное имя героя.')
        path = portrait_dir/(slug+'.png')
        if not path.exists():
            url = 'https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/'+slug+'.png'
            try:
                with urllib.request.urlopen(url,timeout=10) as response:
                    content = response.read(2_000_000)
                temporary = path.with_suffix('.tmp')
                temporary.write_bytes(content)
                with Image.open(temporary) as check:
                    check.verify()
                temporary.replace(path)
            except Exception:
                raise DotaError('Не удалось загрузить портрет героя. Проверь интернет и повтори команду.')
        self.check(stop)
        frame = self.desktop.snapshot()
        with Image.open(path) as portrait:
            point = portrait_location(frame.image,portrait)
        if point is None:
            raise DotaError('Портрет героя не найден уверенно. Сбрось фильтр героев или выбери портрет вручную.')
        fresh = self.desktop.snapshot()
        x,y = point
        crop = (max(0,x-22),max(0,y-15),min(frame.image.width,x+22),min(frame.image.height,y+15))
        if fresh.image.size != frame.image.size or max(ImageStat.Stat(ImageChops.difference(frame.image.crop(crop),fresh.image.crop(crop))).mean) > 8:
            raise DotaError('Экран изменился во время поиска героя. Повтори команду.')
        self.click(fresh,point,stop)
        frame = self.desktop.snapshot()
        title = find_label(frame.labels,[hero['hero_name']], (.5,0,1,.85), frame.image.size)
        pick = find_label(frame.labels,['ВЫБРАТЬ ГЕРОЯ','ВЫБРАТЬ','PICK HERO','LOCK IN'], (.5,0,1,1), frame.image.size)
        if not title or not pick:
            raise DotaError('Не удалось подтвердить героя и кнопку выбора. Пик не выполняю.')
        self.click(frame,pick.center,stop)
        frame = self.desktop.snapshot()
        if find_label(frame.labels,['ВЫБРАТЬ ГЕРОЯ','ВЫБРАТЬ','PICK HERO','LOCK IN']) or not find_label(frame.labels,[hero['hero_name']]):
            raise DotaError('Не вижу подтверждения пика. Возможно, герой недоступен или сейчас не твой ход.')
        return 'Готово.'

    def close(self):
        self.closed.set()
        self.job_cancel.set()
        self.accept_cancel.set()
