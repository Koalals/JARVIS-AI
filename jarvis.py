"""A local Russian voice-command assistant for Windows."""
from __future__ import annotations

import ctypes
import logging
from logging.handlers import RotatingFileHandler
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from tkinter import ttk
from ui_theme import Theme, RoundedButton, RoundedCard, RoundedField, ScrollCard
import webbrowser
from launch_support import AppCatalog, web_address, key, steam_launch_uri, open_in_opera_gx
# JARVIS_OPERA_GX_V1
from command_router import resolve_command, wake_command, is_interrupt, STOP_GRAMMAR
from speech_input import capture_command, open_input, offer_audio
from jarvis_ai import JarvisAI

ROOT = Path(__file__).resolve().parent
SETTINGS_PATH = ROOT / "settings.json"
MODEL_PATH = ROOT / "models" / "vosk-model-small-ru-0.22"
BG, PANEL, CYAN, WHITE, MUTED = "#f5f5f7", "#ffffff", "#0071e3", "#1d1d1f", "#86868b"
FONT = "Segoe UI"

def perform_action(action):
    if not action:
        return
    kind, target = action
    if kind == "program":
        windows = Path(os.environ.get("WINDIR", r"C:\Windows"))
        executable = windows / target if target == "explorer.exe" else windows / "System32" / target
        subprocess.Popen([str(executable)], shell=False)
    elif kind == "url":
        open_in_opera_gx(target)
    elif kind == "file":
        if not Path(target).is_file():
            raise FileNotFoundError(target)
        os.startfile(target)
    elif kind == "appid":
        os.startfile("shell:AppsFolder\\" + target)
    elif kind == "steam":
        os.startfile(steam_launch_uri(target))
    else:
        raise ValueError("Неизвестный тип команды запуска.")


def make_voice():
    import win32com.client
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    for token in voice.GetVoices():
        if "419" in token.GetAttribute("Language").lower().split(";"):
            voice.Voice = token
            break
    voice.Rate = 0
    return voice


class PillButton(RoundedButton):
    def __init__(self, parent, text, command):
        super().__init__(parent, parent.winfo_toplevel()._jarvis_theme, text, command,
                         primary=True, width=200, height=48)


class Jarvis:
    def __init__(self, root):
        self.root = root
        try:
            self.preferences = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if not isinstance(self.preferences, dict):
                self.preferences = {}
        except (OSError, ValueError):
            self.preferences = {}
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.closed = threading.Event()
        self.model = None
        self.busy = False
        self.listening = False
        self.auto_enabled = True
        # JARVIS_LIVE_CONVERSATION_1
        self._live_active = threading.Event()
        self.armed_until = 0.0
        self.arm_after_reply = False
        self.pending_text = None
        self.model_loading = True
        self.speech_cancel = threading.Event()
        self.generating = threading.Event()
        self.speaking = threading.Event()
        self.dialogue = JarvisAI()
        self.preferences.pop("clone_voice", None)
        self.dialogue_enabled = self.preferences.get("dialogue", False) is True
        self.catalog = AppCatalog()
        self.dota = None  # Load optional Windows/Dota dependencies only on a game command.
        self.dota_notices = []
        self.last_reply = ""
        self.catalog_window = None
        self.tick = 0
        self.device_ids = [None]
        root.title("JARVIS AI 2.2 Local")
        root.geometry("440x600")
        root.minsize(440, 600)
        root.resizable(False, False)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build_ui()
        self.discover_devices()
        self.add_message("JARVIS", "На связи. Назови меня по имени, затем говори без повторного обращения. Для остановки скажи «Хватит».")
        root.after(70, self.poll)
        root.after(50, self.animate)
        threading.Thread(target=self.load_model, daemon=True).start()
        threading.Thread(target=self.load_catalog, daemon=True).start()
        # JARVIS_DOTA_STACK_GSI_V1
        self._stack_monitor = None
        try:
            from jarvis_dota_stacks import start as start_stacks
            self._stack_monitor = start_stacks(ROOT, make_voice, lambda: self.speaking.is_set())
        except Exception:
            logging.exception("Dota stack reminder startup failed")

    def label(self, parent, text, size=11, color="text", **kw):
        return self.theme.label(parent, text, size, color, **kw)

    def button(self, parent, text, command, primary=False):
        return RoundedButton(parent, self.theme, text, command, primary=primary)

    def build_ui(self):
        self.theme = Theme(self.root, ROOT / "ui_preferences.json")
        self.root._jarvis_theme = self.theme
        self.style = self.theme.style
        self.root.option_add("*Font", (FONT, 10))
        self.root.geometry("540x690")
        self.root.minsize(500, 650)
        self.root.resizable(True, True)

        layout = self.theme.frame(self.root)
        layout.pack(fill="both", expand=True, padx=22, pady=18)
        head = self.theme.frame(layout)
        head.pack(fill="x", pady=(0, 15))
        brand = self.theme.frame(head)
        brand.pack(side="left")
        self.label(brand, "JARVIS", 18, bold=True).pack(anchor="w")
        self.label(brand, "ПЕРСОНАЛЬНЫЙ ПОМОЩНИК", 8, "muted").pack(anchor="w")
        self.button(head, "Настройки", self.show_settings).pack(side="right")

        hero = RoundedCard(layout, self.theme, padding=16, radius=23)
        hero.pack(fill="x", pady=(0, 12))
        self.label(hero.body, "Всегда рядом.", 25, bold=True).pack(pady=(1, 4))
        self.label(hero.body, "Достаточно позвать по имени.", 10, "muted").pack()
        self.orb = self.theme.bind(tk.Canvas(hero.body, width=244, height=76, bd=0,
                                            highlightthickness=0), bg="surface")
        self.orb.pack(pady=(6, 2))
        self.state_text = tk.StringVar(value="Подключаюсь…")
        self.status_label = self.label(hero.body, "", 10, "muted", bold=True, textvariable=self.state_text,
                                       wraplength=430, justify="center")
        self.status_label.pack(pady=(0, 2))

        self.partial = tk.StringVar()
        self.recognition_text = tk.StringVar(value="Распознано: —")
        self.reply_text = tk.StringVar(value="Ответ: —")
        messages = ScrollCard(layout, self.theme, padding=16)
        self.label(messages.body, "РАСПОЗНАВАНИЕ", 9, "muted", bold=True).pack(anchor="w", pady=(0, 6))
        heard = self.label(messages.body, "", 11, textvariable=self.recognition_text,
                           wraplength=420, justify="left", anchor="w")
        heard.pack(fill="x")
        self.theme.frame(messages.body, "border", height=1).pack(fill="x", pady=12)
        reply_title = self.label(messages.body, "ОТВЕТ ДЖАРВИСА", 9, "muted", bold=True)
        reply_title.pack(anchor="w", pady=(0, 6))
        reply = self.label(messages.body, "", 11, textvariable=self.reply_text,
                           wraplength=420, justify="left", anchor="w")
        reply.pack(fill="x")
        def fit_messages(event):
            width = max(120, event.width-2)
            if int(heard.cget("wraplength")) != width:
                heard.configure(wraplength=width)
                reply.configure(wraplength=width)
        messages.body.bind("<Configure>", fit_messages, add="+")
        self.recognition_text.trace_add("write", lambda *_: messages.after_idle(messages.scroll_to))
        self.reply_text.trace_add("write", lambda *_: messages.after_idle(lambda: messages.scroll_to(reply_title)))

        # All existing controls keep their original commands and state interface.
        footer = self.theme.frame(layout)
        footer.pack(side="bottom", fill="x", pady=(14, 0))
        messages.pack(fill="both", expand=True)
        self.mic = PillButton(footer, "Слушать", self.listen)
        self.mic.pack(pady=(0, 12))
        self.mic.configure(state="disabled")
        entry_row = self.theme.frame(footer)
        entry_row.pack(fill="x")
        field = RoundedField(entry_row, self.theme)
        field.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.command_entry = field.entry
        self.command_entry.bind("<Return>", self.submit_entry)
        self.send_button = RoundedButton(entry_row, self.theme, "Выполнить", self.submit_entry,
                                         primary=True, width=130, height=44)
        self.send_button.pack(side="right")
        self.label(footer, "Введи команду и нажми Enter", 9, "muted").pack(anchor="w", pady=(5, 5))
        self.link(footer, "Приложения и сайты  ›", self.show_catalog).pack(pady=(0, 1))
        self.link(footer, "Полный ответ Джарвиса", lambda: messagebox.showinfo("Джарвис", self.last_reply or "Пока нет ответа", parent=self.root)).pack()

        self.settings_window = tk.Toplevel(self.root)
        self.settings_window.withdraw()
        self.settings_window.title("Настройки Jarvis")
        self.settings_window.geometry("490x490")
        self.settings_window.minsize(465, 470)
        self.theme.bind(self.settings_window, bg="bg")
        self.settings_window.transient(self.root)
        self.settings_window.protocol("WM_DELETE_WINDOW", self.settings_window.withdraw)
        controls = self.theme.frame(self.settings_window)
        controls.pack(fill="both", expand=True, padx=22, pady=20)
        self.label(controls, "Настройки", 23, bold=True).pack(anchor="w", pady=(0, 15))
        audio = RoundedCard(controls, self.theme, padding=16)
        audio.pack(fill="x", pady=(0, 12))
        self.label(audio.body, "ГОЛОС И НЕЙРОСЕТЬ", 9, "muted", bold=True).pack(anchor="w", pady=(0, 10))
        self.label(audio.body, "Микрофон · выбор на паузе", 10).pack(anchor="w", pady=(0, 7))
        self.device = ttk.Combobox(audio.body, state="readonly", font=(FONT, 10))
        self.device.pack(fill="x", pady=(0, 10))
        self.sound = tk.BooleanVar(value=self.preferences.get("speak", False) is True)
        self.dialogue_mode = tk.BooleanVar(value=self.dialogue_enabled)
        ttk.Checkbutton(audio.body, text="Системный голос Windows", variable=self.sound).pack(anchor="w")
        ttk.Checkbutton(audio.body, text="Локальный диалог Qwen (Ollama)", variable=self.dialogue_mode).pack(anchor="w", pady=(3, 0))
        appearance = RoundedCard(controls, self.theme, padding=16)
        appearance.pack(fill="x", pady=(0, 12))
        self.label(appearance.body, "ВНЕШНИЙ ВИД", 9, "muted", bold=True).pack(anchor="w", pady=(0, 6))
        self.theme_choice = tk.StringVar(value=self.theme.name)
        theme_row = self.theme.frame(appearance.body)
        theme_row.pack(fill="x")
        for value, title in (("dark", "Тёмная"), ("light", "Светлая")):
            ttk.Radiobutton(theme_row, text=title, value=value, variable=self.theme_choice,
                            command=lambda: self.theme.set(self.theme_choice.get())).pack(side="left", padx=(0, 22))
        self.label(appearance.body, "Тема применяется сразу и запоминается.", 9, "muted").pack(anchor="w", pady=(5, 0))
        self.catalog_text = tk.StringVar(value="Ищу установленные приложения…")
        self.label(controls, "", 9, "muted", textvariable=self.catalog_text, wraplength=400, justify="left").pack(anchor="w", pady=(2, 0))
        self.device.bind("<<ComboboxSelected>>", self.save_preferences)
        self.sound.trace_add("write", self.save_preferences)
        self.dialogue_mode.trace_add("write", self.save_preferences)

    def save_preferences(self, *_):
        self.dialogue_enabled = self.dialogue_mode.get()
        self.preferences.update(microphone=self.device.get(), speak=self.sound.get(),
                                dialogue=self.dialogue_enabled)
        try:
            temporary = SETTINGS_PATH.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.preferences, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(SETTINGS_PATH)
        except OSError:
            self.state_text.set("Не удалось сохранить настройки")

    def link(self, parent, text, command):
        return RoundedButton(parent, self.theme, text, command, height=30, quiet=True)

    def show_settings(self):
        self.settings_window.deiconify()
        self.settings_window.lift()

    def load_catalog(self):
        try:
            count = self.catalog.refresh()
            self.events.put(("catalog", count))
        except Exception:
            logging.exception("Application catalog refresh failed")
            self.events.put(("catalog", -1))

    def show_catalog(self):
        if self.catalog_window and self.catalog_window.winfo_exists():
            self.catalog_window.lift()
            return
        win = self.catalog_window = tk.Toplevel(self.root)
        win.title("Приложения и сайты")
        win.geometry("760x560")
        win.minsize(640, 450)
        self.theme.bind(win, bg="bg")
        win.transient(self.root)
        self.label(win, "Приложения и сайты", 23, bold=True).pack(anchor="w", padx=24, pady=(20, 5))
        self.label(win, "Скажи «Джарвис, открой» и имя из списка.", 10, "muted").pack(anchor="w", padx=24, pady=(0, 10))
        self.link(win, "Обновить список", lambda: threading.Thread(target=self.load_catalog, daemon=True).start()).pack(anchor="e", padx=24, pady=(0, 6))
        search = tk.StringVar()
        search_row = self.theme.frame(win)
        search_row.pack(fill="x", padx=24, pady=(0, 12))
        self.label(search_row, "Поиск", 10, "muted").pack(side="left", padx=(0, 12))
        search_field = RoundedField(search_row, self.theme, textvariable=search)
        search_field.pack(side="left", fill="x", expand=True)
        table_frame = self.theme.frame(win, "surface")
        tree = ttk.Treeview(table_frame, columns=("name", "kind"), show="headings", height=10)
        tree.heading("name", text="Голосовое имя")
        tree.heading("kind", text="Тип")
        tree.column("name", width=430, minwidth=240)
        tree.column("kind", width=140, minwidth=120, stretch=False)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        visible = []

        def refresh(*_):
            if not win.winfo_exists():
                return
            query = search.get().strip()
            normalized = key(query)
            visible[:] = [x for x in self.catalog.entries() if not query or query.casefold() in x['name'].casefold()
                          or (normalized and normalized in key(x['name']))]
            tree.delete(*tree.get_children())
            for i, item in enumerate(visible):
                tree.insert('', 'end', iid=str(i), values=(item['name'], {'url': 'Сайт', 'steam': 'Игра Steam'}.get(item['kind'], 'Приложение')))

        def add(kind):
            if kind == 'file':
                target = filedialog.askopenfilename(parent=win, title="Выбери приложение", filetypes=[("Приложения и ярлыки", "*.exe *.lnk")])
            else:
                target = simpledialog.askstring("Добавить сайт", "Адрес страницы:", parent=win)
            if not target:
                return
            name = simpledialog.askstring("Голосовое имя", "Как называть его в команде?", parent=win)
            if not name:
                return
            try:
                self.catalog.add(name, kind, target)
                refresh()
            except (OSError, ValueError) as exc:
                messagebox.showerror("Не удалось сохранить", str(exc), parent=win)

        def open_selected():
            selection = tree.selection()
            if selection:
                item = visible[int(selection[0])]
                self.submit('открой ' + ('сайт ' if item['kind'] == 'url' else 'приложение ') + item['name'])

        def name_selected():
            selection = tree.selection()
            if not selection:
                return
            item = visible[int(selection[0])]
            name = simpledialog.askstring("Голосовое имя", "Как называть его в команде?", parent=win)
            if name:
                try:
                    self.catalog.add(name, item['kind'], item['target'])
                    refresh()
                except (OSError, ValueError) as exc:
                    messagebox.showerror("Не удалось сохранить", str(exc), parent=win)

        controls = self.theme.frame(win)
        controls.pack(side="bottom", fill="x", padx=24, pady=16)
        table_frame.pack(fill="both", expand=True, padx=24)
        self.button(controls, "+ Приложение", lambda: add('file')).pack(side="left", padx=(0, 8))
        self.button(controls, "+ Сайт", lambda: add('url')).pack(side="left", padx=(0, 8))
        self.button(controls, "Дать имя", name_selected).pack(side="left", padx=(0, 8))
        self.button(controls, "Открыть", open_selected, True).pack(side="right")
        search.trace_add('write', refresh)
        self.catalog_refresh = refresh
        refresh()

    def discover_devices(self):
        names = ["Микрофон Windows по умолчанию"]
        self.device_ids = [None]
        try:
            import sounddevice as sd
            hosts = sd.query_hostapis()
            for index, item in enumerate(sd.query_devices()):
                if item["max_input_channels"] > 0:
                    names.append(f"{item['name']} [{hosts[item['hostapi']]['name']}] #{index}")
                    self.device_ids.append(index)
        except Exception:
            logging.exception("Microphone enumeration failed")
        self.device.configure(values=names)
        saved = self.preferences.get("microphone")
        selected = next((i for i, name in enumerate(names) if name == saved or (saved and name.startswith(saved + " ["))), 0)
        self.device.current(selected)

    def load_model(self):
        try:
            from vosk import Model, SetLogLevel
            SetLogLevel(-1)
            if not (MODEL_PATH / "am" / "final.mdl").is_file():
                raise FileNotFoundError("Vosk model missing. Run Setup.bat.")
            self.model = Model(str(MODEL_PATH))
            # JARVIS_TRACK_LANGUAGE_V5
            from jarvis_track_language import preload
            threading.Thread(target=preload, daemon=True).start()
            self.events.put(("ready", None))
        except Exception:
            logging.exception("Vosk model load failed")
            self.events.put(("model_error", "Модель речи недоступна. Запусти Setup.bat; текстовые команды работают."))

    def add_message(self, name, text):
        if name == "JARVIS":
            self.last_reply = text
            self.reply_text.set("Ответ: " + (text[:280] + "…" if len(text) > 280 else text))
        else:
            self.recognition_text.set("Команда: " + text[:160])

    def refresh_mic(self):
        stopping = self.busy and not self.listening
        self.mic.configure(text="Остановить" if stopping else ("Пауза" if self.listening else "Слушать"),
                           state="normal" if stopping or self.listening or (self.model is not None and not self.busy) else "disabled")
        self.device.configure(state="disabled" if self.busy else "readonly")
        self.send_button.configure(state="disabled" if self.busy and not self.listening and not stopping else "normal")

    def resume_listening(self):
        if self.dota_notices and not self.busy and not self.closed.is_set():
            self.deliver_dota_notice()
            return
        if self.auto_enabled and not self.busy and not self.closed.is_set():
            self.listen(automatic=True)

    def deliver_dota_notice(self):
        if self.busy or not self.dota_notices or self.closed.is_set():
            return
        from jarvis_action_status import dota_notice
        reply = dota_notice(self.dota_notices.pop(0))
        self.speech_cancel.clear()
        self.busy = True
        self.refresh_mic()
        device_id = self.device_ids[max(self.device.current(), 0)]
        threading.Thread(target=self.execute, args=(reply, None, self.sound.get(), device_id), daemon=True).start()

    def listen(self, automatic=False):
        if self.busy and not self.listening and not automatic:
            self.submit("хватит")
            return
        if self.listening:
            if not automatic:
                self.auto_enabled = False
                self._live_active.clear()
                self.arm_after_reply = False
                self.armed_until = 0.0
                self.cancel.set()
            return
        if self.busy or self.model is None:
            return
        self.busy = self.listening = True
        self.auto_enabled = True
        self.cancel.clear()
        self.partial.set("")
        self.state_text.set("Диалог активен · слушаю" if self._live_active.is_set() else "Ожидаю имя «Джарвис»")
        self.refresh_mic()
        device_id = self.device_ids[max(self.device.current(), 0)]
        deadline = float("inf") if self._live_active.is_set() else None
        threading.Thread(target=self.capture, args=(device_id, deadline), daemon=True).start()

    def capture(self, device_id, deadline):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer
            audio = queue.Queue(maxsize=60)

            def callback(data, frames, timing, status):
                offer_audio(audio, data)

            with open_input(sd, device_id, callback) as rate:
                recognizer = KaldiRecognizer(self.model, rate)
                result = capture_command(recognizer, audio, self.cancel, self.closed, deadline,
                                         lambda kind, data: self.events.put((kind, data)), rate=rate)
            self.events.put(("heard", None if self.cancel.is_set() else result))
        except Exception:
            logging.exception("Microphone capture failed")
            self.events.put(("error", "Не удалось включить микрофон. Выбери другое устройство или проверь разрешения Windows."))

    def submit_entry(self, _=None):
        text = self.command_entry.get().strip()
        if self.busy and not self.listening and not is_interrupt(text):
            return
        if text:
            self.command_entry.delete(0, "end")
            self.submit(text)

    def submit(self, text=None):
        text = (text or "").strip()
        if is_interrupt(text):
            self._live_active.clear()
            self.arm_after_reply = False
            self.armed_until = 0.0
            self.pending_text = None
            self.speech_cancel.set()
            if self.listening:
                self.cancel.set()
            self.partial.set("")
            self.state_text.set("Останавливаю…" if self.busy and not self.listening else "Ожидаю имя «Джарвис»")
            if not self.busy:
                self.root.after(100, self.resume_listening)
            return
        if self.listening and text:
            self.pending_text = text
            self.cancel.set()
            return
        if self.busy:
            return
        if not text:
            return
        self.add_message("ТЫ", text)
        from command_router import WAKE
        if WAKE.match(text):
            self._live_active.set()
        if wake_command(text) == "Джарвис":
            self._live_active.set()
        try:
            # JARVIS_SNACKS_PROTOCOL_1
            from jarvis_snacks import route as route_snacks
            snack_request = route_snacks(text)
            if snack_request is not None:
                reply, action = snack_request
            else:
                # JARVIS_AI_V22
                from jarvis_ai import route_request
                # JARVIS_YANDEX_MUSIC_V2
                from jarvis_yandex_music import route as route_music
                # JARVIS_DOTA_INVITE_V1: explicit phrase takes priority over AI and music.
                from telegram_dota_invite import route as route_invite
                # JARVIS_DOTA_STACK_GSI_V1
                from jarvis_dota_stacks import route as route_stacks
                stack_request = route_stacks(text)
                invite_request = None if stack_request is not None else route_invite(text)
                if stack_request is not None:
                    reply, action = stack_request
                elif invite_request is not None:
                    reply, action = invite_request
                else:
                    music_request = route_music(text)
                    if music_request is not None:
                        reply, action = music_request
                    else:
                        reply, action = route_request(self.dialogue, text, self.catalog, resolve_command)
        except Exception:
            logging.exception("Command routing failed")
            reply, action = "Не удалось разобрать команду. Подробности в jarvis.log.", None
        # JARVIS_SHORT_ACTIONS_V4
        from jarvis_action_status import explicit_action, fail
        if action is None and explicit_action(text):
            logging.info("Unresolved local command: %s", reply)
            reply = fail()
        if action and action[0] == "dialogue" and not (self.dialogue_enabled or self._live_active.is_set()):
            reply, action = "Диалог выключен в настройках. Включи его, чтобы поговорить.", None
        if action and action[0] == "dialogue_start":
            self._live_active.set()
        elif action and action[0] == "dialogue_stop":
            self._live_active.clear()
        self.arm_after_reply = False
        self.speech_cancel.clear()
        self.busy = True
        waiting_ai = action and (action[0] == "dialogue" or (action[0] == "ai_local" and action[1][0] == "check_model"))
        if waiting_ai:
            self.generating.set()
        self.state_text.set("Запрос к локальной Qwen…" if waiting_ai else "Выполняю…")
        self.add_message("JARVIS", "Ожидаю ответ Ollama…" if waiting_ai else "Обрабатываю текущую команду…")
        self.refresh_mic()
        device_id = self.device_ids[max(self.device.current(), 0)]
        threading.Thread(target=self.execute, args=(reply, action, self.sound.get(), device_id), daemon=True).start()

    def monitor_interrupt(self, device_id, finished, ready):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer
            chunks = queue.Queue(maxsize=60)

            def callback(data, frames, timing, status):
                offer_audio(chunks, data)

            with open_input(sd, device_id, callback) as rate:
                recognizer = KaldiRecognizer(self.model, rate, json.dumps(STOP_GRAMMAR, ensure_ascii=False))
                ready.set()
                while not finished.is_set() and not self.closed.is_set():
                    try:
                        data = chunks.get(timeout=.1)
                    except queue.Empty:
                        continue
                    final = recognizer.AcceptWaveform(data)
                    result = json.loads(recognizer.Result() if final else recognizer.PartialResult())
                    if final and not finished.is_set() and not self.closed.is_set() and is_interrupt(result.get("text", "")):
                        self._live_active.clear()
                        self.speech_cancel.set()
                        self.events.put(("live_sleep", None))
                        break
        except Exception:
            logging.exception("Voice interrupt monitoring failed")
            if not finished.is_set() and not self.closed.is_set():
                self.events.put(("interrupt_unavailable", None))
        finally:
            ready.set()

    def speak_reply(self, reply, speak, device_id=None, monitor_interrupt=True):
        if not speak or not reply or self.closed.is_set():
            return
        finished, ready = threading.Event(), threading.Event()
        monitor = None
        if self.speech_cancel.is_set():
            return
        self.speaking.set()
        try:
            import pythoncom
            pythoncom.CoInitialize()
            try:
                self.events.put(("speaking", None))
                if monitor_interrupt and self.auto_enabled and self.model is not None:
                    monitor = threading.Thread(target=self.monitor_interrupt, args=(device_id, finished, ready), daemon=True)
                    monitor.start()
                    ready.wait(timeout=2)
                if not self.speech_cancel.is_set() and not self.closed.is_set():
                    voice = make_voice()
                    voice.Speak(reply, 17)
                    while not voice.WaitUntilDone(50):
                        if self.closed.is_set() or self.speech_cancel.is_set():
                            voice.Speak("", 3)
                            break
                    del voice
                if self.speech_cancel.is_set() or self.closed.is_set():
                    self.events.put(("interrupted", None))
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            logging.exception("Speech output failed")
            self.events.put(("voice_error", None))
        finally:
            finished.set()
            if monitor is not None:
                monitor.join(timeout=3)
            self.speaking.clear()

    # JARVIS_AI_V1
    def ai_prepare(self, action):
        from jarvis_ai import prepare_action
        return prepare_action(action, self.catalog, resolve_command,
                              telegram_available=(ROOT / "telegram_callup.py").is_file())

    def ai_confirm(self, prompt, title):
        if self.closed.is_set() or self.speech_cancel.is_set():
            return False
        event = threading.Event()
        result = {"accepted": False}
        self.events.put(("ai_confirm", (prompt, title, event, result)))
        deadline = time.monotonic() + 180
        while not event.wait(0.1):
            if self.closed.is_set() or self.speech_cancel.is_set() or time.monotonic() >= deadline:
                result["expired"] = True
                return False
        return result["accepted"] and not self.closed.is_set() and not self.speech_cancel.is_set()

    def ai_perform(self, item):
        from jarvis_ai import AIError
        from jarvis_generation_cancel import check_cancelled
        check_cancelled()
        if self.closed.is_set():
            raise AIError("Джарвис закрывается.")
        label, action = item
        if action[0] == "dota":
            if self.dota is None:
                try:
                    from dota_control import DotaController
                    self.dota = DotaController(lambda text: self.events.put(("dota_notice", text)))
                except ImportError:
                    return "Запусти Setup_Dota.bat для игровых команд."
            return self.dota.handle(action[1])
        if action[0] == "telegram_callup":
            from telegram_callup import run_callup
            def open_telegram_app():
                _, app_action = resolve_command("открой приложение телеграм", catalog=self.catalog)
                if not app_action or app_action[0] not in {"file", "appid", "program"}:
                    raise RuntimeError("Telegram Desktop not found")
                perform_action(app_action)
            return run_callup(preview=False, open_app=open_telegram_app)
        perform_action(action)
        return "Готово."

    def execute(self, reply, action, speak, device_id=None):
        from jarvis_generation_cancel import GenerationCancelled, generation_scope
        execution_failed = False
        cancelled = False
        generation = self.generating.is_set()
        finished, ready = threading.Event(), threading.Event()
        monitor = None
        try:
            if self.auto_enabled and self.model is not None and not self.speech_cancel.is_set():
                monitor = threading.Thread(target=self.monitor_interrupt, args=(device_id, finished, ready), daemon=True)
                monitor.start()
                if generation:
                    ready.wait(timeout=0.8)
            if self.speech_cancel.is_set() or self.closed.is_set():
                raise GenerationCancelled()
            # JARVIS_DOTA_STACK_GSI_V1
            # JARVIS_SNACKS_PROTOCOL_1
            if action and action[0] == "vkusvill_snacks":
                from jarvis_snacks import run as run_snacks
                reply = run_snacks(self.ai_confirm, lambda: self.closed.is_set() or self.speech_cancel.is_set(), preview=bool(action[1]))
            elif action and action[0] == "dota_stack_timer":
                reply = self._stack_monitor.command(action[1]) if self._stack_monitor is not None else "Не получается."
            elif action and action[0] == "yandex_music_local":
                from jarvis_yandex_music import execute as execute_music
                reply = execute_music(action[1], self.catalog)
            elif action and action[0] == "dota":
                if self.dota is None:
                    try:
                        from dota_control import DotaController
                        self.dota = DotaController(lambda text: self.events.put(("dota_notice", text)))
                    except ImportError as exc:
                        raise RuntimeError("Запусти Setup_Dota.bat для игровых команд.") from exc
                reply = self.dota.handle(action[1])
            # JARVIS_DOTA_INVITE_V1
            elif action and action[0] == "telegram_dota_invite":
                from telegram_dota_invite import run as send_invite
                reply = send_invite(preview=bool(action[1]))
            # JARVIS_TELEGRAM_CALLUP_V1
            elif action and action[0] == "telegram_callup":
                from telegram_callup import run_callup
                def open_telegram_app():
                    _, app_action = resolve_command("открой приложение телеграм", catalog=self.catalog)
                    if not app_action or app_action[0] not in {"file", "appid", "program"}:
                        raise RuntimeError("Telegram Desktop not found")
                    perform_action(app_action)
                reply = run_callup(preview=bool(action[1]), open_app=open_telegram_app)
            elif action and action[0] == "close_dota":
                # Only the fixed Dota 2 process; no /F, no shell, no arbitrary target.
                taskkill = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "taskkill.exe"
                result = subprocess.run([str(taskkill), "/IM", "dota2.exe"],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if result.returncode == 0:
                    reply = "Запрос на закрытие Dota 2 передан Windows."
                else:
                    reply = "Не удалось закрыть Dota 2, или игра уже закрыта."
            # JARVIS_CLOSE_APPS_V1
            elif action and action[0] == "close_app_window":
                from jarvis_close_apps import close_application
                reply = close_application(action[1], self.catalog)
            elif action and action[0] == "ai_local":
                if generation:
                    with generation_scope(self.speech_cancel):
                        reply = self.dialogue.local(action[1], self.ai_prepare, self.ai_confirm, self.ai_perform)
                else:
                    reply = self.dialogue.local(action[1], self.ai_prepare, self.ai_confirm, self.ai_perform)
            elif action and action[0] == "dialogue":
                with generation_scope(self.speech_cancel):
                    reply = self.dialogue.ask(action[1], self.ai_prepare, self.ai_confirm, self.ai_perform)
            elif action and action[0] == "dialogue_clear":
                self.dialogue.clear()
            elif action and action[0] in {"dialogue_stop", "dialogue_start"}:
                self.events.put(("dialogue_mode", action[0] == "dialogue_start"))
            else:
                perform_action(action)
        except GenerationCancelled:
            cancelled = True
        except Exception as exc:
            execution_failed = True
            logging.exception("Command execution failed")
            if action and action[0] == "dota":
                reply = f"Команда Dota не выполнена: {exc}"
            else:
                reply = "Не удалось выполнить команду. Проверь приложение. Подробности в jarvis.log."
        finally:
            self.generating.clear()
        try:
            if cancelled or self.speech_cancel.is_set():
                self.events.put(("generation_cancelled" if generation else "interrupted", None))
                return
            from jarvis_action_status import final_reply
            reply = final_reply(action, reply, execution_failed)
            if reply and not self.speech_cancel.is_set():
                if monitor is not None:
                    ready.wait(timeout=0.8)
                if not self.speech_cancel.is_set():
                    self.events.put(("reply", reply))
                    self.speak_reply(reply, speak, device_id, monitor_interrupt=False)
        finally:
            finished.set()
            if monitor is not None:
                monitor.join(timeout=3)
            self.events.put(("done", None))

    def poll(self):
        if self.closed.is_set():
            return
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "catalog":
                    self.catalog_text.set(f"Приложений и игр найдено: {data}" if data >= 0 else "Приложение можно добавить вручную")
                    if self.catalog_window and self.catalog_window.winfo_exists():
                        self.catalog_refresh()
                elif kind == "dota_notice":
                    self.dota_notices.append(data)
                    # Stop the wake-word listener even if background noise
                    # filled Vosk's partial transcript. Otherwise the result
                    # stays queued and Jarvis silently waits for another turn.
                    if self.listening:
                        self.cancel.set()
                    elif not self.busy:
                        self.deliver_dota_notice()
                elif kind == "ready":
                    self.model_loading = False
                    if not self.busy:
                        self.state_text.set("Готов к команде")
                    self.refresh_mic()
                    self.resume_listening()
                elif kind == "partial":
                    self.partial.set(data)
                    self.recognition_text.set("Слышу: " + data[:160])
                elif kind == "recognition":
                    self.recognition_text.set("Распознано: " + data[:160])
                elif kind == "ai_confirm":
                    prompt, title, event, result = data
                    try:
                        if not result.get("expired") and not self.closed.is_set() and not self.speech_cancel.is_set():
                            self.state_text.set("Ожидаю подтверждение…")
                            self.add_message("JARVIS", "Подтверди предложенное действие в открывшемся окне.")
                            result["accepted"] = messagebox.askyesno(title, prompt, parent=self.root, default="no")
                            self.state_text.set("Выполняю…")
                    finally:
                        event.set()
                elif kind == "dialogue_mode":
                    self.dialogue_mode.set(data)
                elif kind == "model_error":
                    self.model_loading = False
                    self.auto_enabled = False
                    self.add_message("JARVIS", data)
                    self.state_text.set("Речь недоступна · текстовый режим")
                    self.refresh_mic()
                elif kind == "heard":
                    self.busy = self.listening = False
                    self.partial.set("")
                    self.state_text.set("На паузе" if not self.auto_enabled else ("Диалог активен · слушаю" if self._live_active.is_set() else "Ожидаю имя «Джарвис»"))
                    self.refresh_mic()
                    if self.pending_text is not None:
                        text, self.pending_text = self.pending_text, None
                        self.submit(text)
                    else:
                        command = data[1] if data else None
                        from command_router import WAKE
                        woke = bool(data and WAKE.match(data[0].strip()))
                        if command is not None and self.auto_enabled and not self.cancel.is_set() and (woke or self._live_active.is_set()):
                            if not is_interrupt(command) and woke:
                                self._live_active.set()
                            self.submit(command)
                        elif self.dota_notices:
                            self.deliver_dota_notice()
                        else:
                            self.root.after(100, self.resume_listening)
                elif kind == "reply":
                    self.add_message("JARVIS", data)
                elif kind == "speaking":
                    self.state_text.set("Говорю…")
                    self.refresh_mic()
                elif kind == "live_sleep":
                    self._live_active.clear()
                    self.arm_after_reply = False
                    self.armed_until = 0.0
                    self.pending_text = None
                    self.partial.set("")
                    self.state_text.set("Ожидаю имя «Джарвис»")
                    self.refresh_mic()
                elif kind == "generation_cancelled":
                    self._live_active.clear()
                    self.arm_after_reply = False
                    self.armed_until = 0.0
                    self.add_message("JARVIS", "Генерация остановлена.")
                    self.refresh_mic()
                elif kind == "interrupted":
                    self._live_active.clear()
                    self.arm_after_reply = False
                    self.armed_until = 0.0
                elif kind == "interrupt_unavailable":
                    self.state_text.set("Можно остановить кнопкой «Остановить»")
                elif kind == "voice_error":
                    self.state_text.set("Голос недоступен · см. jarvis.log")
                elif kind in {"done", "error"}:
                    self.busy = self.listening = False
                    self.partial.set("")
                    self.state_text.set((("Диалог активен · слушаю" if self._live_active.is_set() else "Ожидаю имя «Джарвис»") if self.auto_enabled else "На паузе") if self.model else "Доступен текстовый ввод")
                    self.refresh_mic()
                    if kind == "error":
                        self.auto_enabled = False
                        self._live_active.clear()
                        self.add_message("JARVIS", data)
                        self.state_text.set("Проверь микрофон")
                        if self.pending_text is not None:
                            text, self.pending_text = self.pending_text, None
                            self.submit(text)
                    else:
                        self.armed_until = 0.0
                        self.arm_after_reply = False
                        self.root.after(100, self.resume_listening)
        except queue.Empty:
            pass
        self.root.after(70, self.poll)

    def animate(self):
        if self.closed.is_set():
            return
        self.tick += 1
        self.orb.delete("all")
        c = self.theme.colors
        active = self.listening or self.busy
        color = c["accent"] if active else c["wave_idle"]
        for i in range(9):
            envelope = 1 - abs(i - 4) / 5
            wave = .5 + .5 * math.sin(self.tick / 13 + i * .65)
            height = 8 + envelope * (12 + 36 * wave) if active else 8
            x = 58 + i * 16
            self.orb.create_line(x, 38-height/2, x, 38+height/2, fill=color, width=7, capstyle="round")
        self.status_label.configure(fg=c["success"] if self.listening else c["accent"] if self.busy else c["muted"])
        self.root.after(85, self.animate)

    def close(self):
        self.closed.set()
        self._live_active.clear()
        # JARVIS_DOTA_STACK_GSI_V1
        if self._stack_monitor is not None:
            try:
                self._stack_monitor.close()
            except Exception:
                logging.exception("Dota stack reminder shutdown failed")
        if self.dota is not None:
            self.dota.close()
        self.speech_cancel.set()
        self.cancel.set()
        self.root.destroy()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    logging.basicConfig(level=logging.INFO, handlers=[RotatingFileHandler(ROOT / "jarvis.log", maxBytes=500_000, backupCount=2, encoding="utf-8")], format="%(asctime)s %(levelname)s %(message)s")
    logging.info("Jarvis clean edition started")
    root = tk.Tk()
    def report_callback_error(exc_type, exc, tb):
        logging.error("Interface callback failed", exc_info=(exc_type, exc, tb))
    root.report_callback_exception = report_callback_error
    try:
        Jarvis(root)
        root.mainloop()
    except Exception:
        logging.exception("Jarvis startup or main loop failed")
        raise


if __name__ == "__main__":
    main()
