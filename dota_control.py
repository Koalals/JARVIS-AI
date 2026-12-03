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
from dota_vision import find_label, role_panel, role_selection_notice, accept_button, portrait_location, normalized, search_button, recognize_search_region

DOTA_VERSION = 'R5'
DATA = Path(__file__).resolve().parent / 'dota'
HEROES = json.loads((DATA/'heroes.json').read_text(encoding='utf-8'))


class DotaController:
    def __init__(self, notify, desktop=None, settings_path=None):
        self.desktop = desktop or DotaDesktop()
        self.notify = lambda text: notify(f'[Dota {DOTA_VERSION}] {text}')
        logging.info('Dota %s loaded from %s', DOTA_VERSION, __file__)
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
        self.trace = []
        self.before_click_frame = None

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
            roles = command.get('roles')
            if not roles and action == 'set_roles':
                return 'Назови роли от одного до пяти.'
            self.accept_cancel.set()
            # Search without named roles uses the current visible selection,
            # never an older value saved in settings.json.
            desired = tuple(roles) if roles else None
            self.start_job(lambda stop: self.configure_and_search(desired, action == 'find_match', stop))
            return f'[Dota {DOTA_VERSION}] Выполняю.'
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
        self.before_click_frame = frame
        self.add_trace('click', point=point, bounds=getattr(frame, 'bounds', None))
        try:
            self.desktop.click(frame, point)
        except DotaError as exc:
            self.add_trace('click_error', error=str(exc))
            try:
                last = self.desktop.snapshot()
            except Exception:
                last = frame
            raise DotaError(str(exc) + self.save_role_diagnostic(last, 'click_error')) from exc
        stop.wait(.45)
        self.check(stop)

    def add_trace(self, event, **values):
        self.trace.append({'event': event, **values})
        self.trace = self.trace[-40:]

    def save_role_diagnostic(self, frame, reason, extra_labels=()):
        """Keep only the latest local Dota frame and its OCR labels, on failure."""
        try:
            folder = DATA / 'debug'
            folder.mkdir(parents=True, exist_ok=True)
            frame.image.save(folder / 'last_dota.png')
            before_path = folder / 'before_click.png'
            if self.before_click_frame is not None:
                self.before_click_frame.image.save(before_path)
            else:
                before_path.unlink(missing_ok=True)
            info = {'version': DOTA_VERSION, 'module': str(Path(__file__).resolve()),
                    'reason': reason, 'image_size': list(frame.image.size),
                    'window_bounds': getattr(frame, 'bounds', None),
                    'trace': self.trace,
                    'labels': [{'text': l.text, 'x': l.x, 'y': l.y,
                                'width': l.width, 'height': l.height} for l in frame.labels],
                    'search_region_labels': [{'text': l.text, 'x': l.x, 'y': l.y,
                                              'width': l.width, 'height': l.height} for l in extra_labels]}
            (folder / 'last_dota.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
            logging.warning('Dota role diagnostic: %s (%s)', reason, folder)
            return ' Снимок и текст сохранены в dota/debug.'
        except Exception:
            logging.exception('Could not save Dota role diagnostic')
            return ' Подробности в jarvis.log.'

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
        panel_attempts = 0
        last_frame = None
        while time.monotonic() < deadline and transitions < 5:
            self.check(stop)
            try:
                frame = self.desktop.snapshot()
            except DotaError:
                stop.wait(1)
                continue
            last_frame = frame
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
                panel_attempts += 1
                if panel_attempts < 3 and time.monotonic() < deadline - .5:
                    stop.wait(.5)
                    continue
                raise DotaError('Не удалось уверенно прочитать галочки. Поиск не запускаю.' + self.save_role_diagnostic(frame, 'role_panel_unrecognized'))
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
        diagnostic = self.save_role_diagnostic(last_frame, 'ranked_panel_not_found') if last_frame is not None else ''
        raise DotaError('Открой панель «Рейтинговая игра» и повтори команду.' + diagnostic)

    @staticmethod
    def role_states(panel):
        return {'auto': panel['automatic']['selected'],
                **{role: state['selected'] for role, state in panel['roles'].items()}}

    @staticmethod
    def same_panel(before, after):
        # Do not require identical pixel coordinates: OCR boxes can shift a
        # little between readings. The six controls must still be in the
        # same area, in the same order, at the same scale.
        points = [before['roles'][r]['center'] for r in range(1, 6)]
        step = abs(points[0][1] - points[4][1]) / 4
        tolerance = max(4, step * .33)
        controls = [(before['automatic'], after['automatic'])]
        controls += [(before['roles'][r], after['roles'][r]) for r in range(1, 6)]
        return all(max(abs(a-b) for a,b in zip(old['center'], new['center'])) <= tolerance
                   for old,new in controls)

    def wait_role_change(self, frame, panel, key, stop):
        """One click, then wait for the intended state to be observed.

        A stale screenshot must not cause another toggle of the same role.
        Temporary missing OCR, hover effects and animation are retried, but
        contradictory states and window movement do not lead to blind clicks.
        """
        before = self.role_states(panel)
        last_frame = frame
        self.add_trace('role_expected', role=key, before=before)
        for attempt in range(5):
            self.check(stop)
            if attempt:
                stop.wait(.35)
                self.check(stop)
            try:
                fresh = self.desktop.snapshot()
            except DotaError as exc:
                self.add_trace('role_capture_error', attempt=attempt+1, error=str(exc))
                continue
            last_frame = fresh
            if getattr(fresh, 'bounds', None) != getattr(frame, 'bounds', None) or fresh.image.size != frame.image.size:
                raise DotaError('Размер окна Dota изменился. Повтори команду.' + self.save_role_diagnostic(fresh, 'window_changed_after_role_click'))
            if self.searching(fresh) or accept_button(fresh.image, fresh.labels):
                raise DotaError('Поиск уже начался. Переключение ролей остановлено.')
            current = role_panel(fresh.image, fresh.labels)
            if not current or not self.same_panel(panel, current):
                self.add_trace('role_panel_unconfirmed', attempt=attempt+1, found=bool(current))
                continue
            observed = self.role_states(current)
            self.add_trace('role_observed', attempt=attempt+1, states=observed)
            if observed[key] == before[key]:
                continue
            if key != 'auto' and any(observed[k] != before[k] for k in before if k != key):
                # Other controls may have been changed by the user or OCR
                # may still be unstable. Do not click anything else yet.
                continue
            return fresh, current
        raise DotaError('Не удалось подтвердить переключение роли после пяти проверок. Поиск не запускаю.' + self.save_role_diagnostic(last_frame, 'role_change_unconfirmed'))

    def configure_and_search(self, desired, search, stop):
        self.trace = []
        self.before_click_frame = None
        self.add_trace('command', desired=desired, search=search)
        if desired is not None and (not desired or any(type(role) is not int or role not in range(1,6) for role in desired)):
            raise DotaError('Назови позиции от одного до пяти.')
        frame, panel = self.ensure_panel(stop, require_search=search)
        if desired is None:
            if not search:
                raise DotaError('Назови позиции от одного до пяти.')
            if panel['automatic']['selected']:
                raise DotaError('Включён автоматический выбор всех ролей. Назови позиции явно или запусти поиск вручную.')
            desired = tuple(sorted(role for role, state in panel['roles'].items() if state['selected']))
            if not desired:
                raise DotaError('Не выбрана ни одна роль. Назови нужные позиции.')
        desired = tuple(sorted(set(desired)))
        for _ in range(8):
            self.check(stop)
            if panel['automatic']['selected']:
                key = 'auto'
                point = panel['automatic']['center']
            else:
                # Enable wanted roles first, avoiding an intermediate empty selection.
                mismatched = [role for role,state in panel['roles'].items() if role in desired and not state['selected']]
                mismatched += [role for role,state in panel['roles'].items() if role not in desired and state['selected']]
                if not mismatched:
                    break
                key = mismatched[0]
                point = panel['roles'][key]['center']
            self.click(frame, point, stop)
            frame, panel = self.wait_role_change(frame, panel, key, stop)
        else:
            raise DotaError('Не удалось подтвердить выбранные роли. Поиск не запускаю.' + self.save_role_diagnostic(frame, 'too_many_role_changes'))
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
        # The button can be redrawn asynchronously after changing roles.
        # Never toggle a role or press search during this verification stage.
        last_frame = frame
        extra = []
        prior_fuzzy = None
        button = None
        for attempt in range(6):
            self.check(stop)
            if attempt:
                stop.wait(.45)
                self.check(stop)
                try:
                    frame = self.desktop.snapshot()
                except DotaError:
                    prior_fuzzy = None
                    continue
            last_frame = frame
            extra = []
            if self.searching(frame) or accept_button(frame.image, frame.labels):
                return 'Поиск уже идёт или матч найден. Повторно кнопку не нажимаю.'
            notice = role_selection_notice(frame.labels)
            if notice:
                raise DotaError(notice)
            current = role_panel(frame.image, frame.labels) if attempt else panel
            if not current:
                prior_fuzzy = None
                continue
            if current['automatic']['selected'] or {r for r,s in current['roles'].items() if s['selected']} != set(desired):
                raise DotaError('Роли изменились после настройки. Поиск не запускаю.' + self.save_role_diagnostic(frame, 'roles_changed_before_search'))
            result = search_button(frame.labels, frame.image.size)
            if result is None or not result[1]:
                # OCR on a smaller, enlarged part of the very same frame.
                try:
                    extra = recognize_search_region(frame.image, high_contrast=bool(attempt % 2))
                except Exception:
                    logging.debug('Targeted Dota search OCR failed', exc_info=True)
                    extra = []
                notice = role_selection_notice(extra)
                if notice:
                    raise DotaError(notice)
                if extra:
                    result = search_button([*frame.labels, *extra], frame.image.size)
            self.add_trace('search_button_read', attempt=attempt+1, candidate=result[0].text if result else None, center=result[0].center if result else None)
            if result:
                candidate, exact = result
                # If only a typo is visible, require a second fresh capture at
                # the same screen location. An exact label is sufficient.
                if exact or (prior_fuzzy is not None and abs(candidate.center[0]-prior_fuzzy[0]) <= 12 and abs(candidate.center[1]-prior_fuzzy[1]) <= 12):
                    # Production adapter checks the original capture age and
                    # focus; if OCR took too long, try another fresh frame.
                    created = getattr(frame, 'created', None)
                    if created is not None and time.monotonic()-created > 2.7:
                        prior_fuzzy = None
                        continue
                    button = candidate
                    break
                prior_fuzzy = candidate.center
            else:
                prior_fuzzy = None
        if not button:
            raise DotaError('Роли выбраны, но кнопку поиска не удалось уверенно распознать после повторных снимков.' + self.save_role_diagnostic(last_frame, 'search_button_unrecognized_after_retries', extra))
        self.click(frame, button.center, stop)
        # A click is sent only once. If confirmation OCR is slow or unclear,
        # do not risk a second click that could cancel an active search.
        for _ in range(15):
            self.check(stop)
            try:
                frame = self.desktop.snapshot()
            except DotaError:
                stop.wait(.5)
                continue
            last_frame = frame
            if self.searching(frame) or accept_button(frame.image,frame.labels):
                return 'Рейтинговый поиск запущен. Позиции: ' + ', '.join(map(str, desired)) + '. Прими матч самостоятельно.'
            notice = role_selection_notice(frame.labels)
            if notice:
                raise DotaError(notice)
            stop.wait(.5)
        raise DotaError('Кнопка нажата один раз, но подтверждение поиска не распознано. Проверь Dota.' + self.save_role_diagnostic(last_frame, 'search_confirmation_unrecognized'))

    @staticmethod
    def searching(frame):
        return any(re.fullmatch(r'(?:поиск игры|поиск матча|идет поиск игры|идет поиск матча|отменить поиск|остановить поиск|cancel search|finding match|finding game|searching for match)(?: [0-9 ]+)?', normalized(label.text)) for label in frame.labels)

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
