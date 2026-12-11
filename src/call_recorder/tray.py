"""Значок в трее: состояние записи, меню и уведомления Windows."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import pystray
from PIL import Image

from call_recorder.controller import ControllerState
from call_recorder.hotkeys import pretty_hotkey
from call_recorder.i18n import strings
from call_recorder.tray_icons import icon, warning_icon

log = logging.getLogger("tray")
BLINK_S = 0.5


class _Blinker:
    """Мигание значка на паузе: красный ↔ серый, пока не остановят."""

    def __init__(self, show: Callable[[Image.Image], None]) -> None:
        self._show = show
        self._stop: threading.Event | None = None

    def start(self) -> None:
        if self._stop is not None:
            return
        self._stop = threading.Event()
        threading.Thread(target=self._run, args=(self._stop,), name="tray-blink", daemon=True).start()

    def stop(self) -> None:
        if self._stop is not None:
            self._stop.set()
            self._stop = None

    def _run(self, stop: threading.Event) -> None:
        frames = (icon("idle"), icon("recording"))
        lit = 0
        while not stop.wait(BLINK_S):
            self._show(frames[lit])
            lit ^= 1


class TrayIcon:
    def __init__(self, hotkey: str, on_toggle: Callable[[], None], on_pause: Callable[[], None],
                 on_open_last: Callable[[], None], on_open_folder: Callable[[], None],
                 on_quit: Callable[[], None], ui_lang: str = "ru",
                 on_open_config: Callable[[], None] | None = None,
                 on_open_logs: Callable[[], None] | None = None) -> None:
        self._tr = strings(ui_lang)
        self._titles: dict[ControllerState, str] = {
            "idle": self._tr.tray_idle,
            "recording": self._tr.tray_recording,
            "finalizing": self._tr.tray_finalizing,
        }
        self._state: ControllerState = "idle"
        self._paused = False
        self._has_last = False
        self._warning: str | None = None
        self._on_quit = on_quit
        self._lock = threading.Lock()
        self._notify_lock = threading.Lock()
        self._pending_notifications: list[tuple[str, str]] = []
        self._running = False
        items: list[pystray.MenuItem] = [
            pystray.MenuItem(lambda item: self._toggle_text(hotkey), lambda: on_toggle(), default=True),
            pystray.MenuItem(lambda item: self._pause_text(), lambda: on_pause(),
                             visible=lambda item: self._recording()),
            pystray.MenuItem(self._tr.menu_open_last, lambda: on_open_last(),
                             enabled=lambda item: self._has_last_transcript()),
            pystray.MenuItem(self._tr.menu_open_folder, lambda: on_open_folder()),
        ]
        if on_open_config is not None:
            items.append(pystray.MenuItem(self._tr.menu_open_config, lambda: on_open_config()))
        if on_open_logs is not None:
            items.append(pystray.MenuItem(self._tr.menu_open_logs, lambda: on_open_logs()))
        items.extend([pystray.Menu.SEPARATOR, pystray.MenuItem(self._tr.menu_quit, self._quit)])
        self._icon = pystray.Icon("call-recorder", icon("idle"), self._titles["idle"], pystray.Menu(*items))
        self._blinker = _Blinker(self._show)

    def run(self) -> None:
        """Блокирует поток до «Выхода»."""
        self._icon.run(setup=self._setup)

    def _setup(self, icon: pystray.Icon) -> None:
        """Показывает значок и отдаёт уведомления, накопившиеся до старта цикла."""
        icon.visible = True
        with self._notify_lock:
            self._running = True
            pending = self._pending_notifications
            self._pending_notifications = []
        for title, text in pending:
            self._send_notify(icon, title, text)

    def set_state(self, state: ControllerState) -> None:
        with self._lock:
            self._state = state
            if state != "recording":
                self._paused = False
            snapshot = (self._paused, self._state)
        self._redraw(*snapshot)

    def set_paused(self, paused: bool) -> None:
        """Пауза: значок мигает красным и серым, в меню — «Продолжить запись»."""
        with self._lock:
            self._paused = paused and self._state == "recording"
            snapshot = (self._paused, self._state)
        self._redraw(*snapshot)

    def _redraw(self, paused: bool, state: ControllerState) -> None:
        with self._lock:
            warning = self._warning
        if warning is not None:
            self._blinker.stop()
            self._icon.icon = warning_icon()
            self._icon.title = warning
            self._icon.update_menu()
            return
        if paused:
            self._blinker.start()
            self._icon.title = self._tr.tray_paused
        else:
            self._blinker.stop()
            self._icon.icon = icon(state)
            self._icon.title = self._titles[state]
        self._icon.update_menu()

    def set_warning(self, message: str | None) -> None:
        """Тревожный значок поверх состояния: виден даже при включённом «Не беспокоить»."""
        with self._lock:
            self._warning = message
            paused, state = self._paused, self._state
        if message is None:
            self._redraw(paused, state)
            return
        self._blinker.stop()
        self._icon.icon = warning_icon()
        self._icon.title = message
        self._icon.update_menu()

    def _show(self, image: Image.Image) -> None:
        with self._lock:
            if self._paused and self._warning is None:
                self._icon.icon = image

    def set_has_last(self, value: bool) -> None:
        with self._lock:
            self._has_last = value
        self._icon.update_menu()

    def notify(self, title: str, text: str) -> None:
        log.info("уведомление: %s — %s", title, text)
        with self._notify_lock:
            if not self._running:
                self._pending_notifications.append((title, text))
                return
        self._send_notify(self._icon, title, text)

    def _send_notify(self, icon: pystray.Icon, title: str, text: str) -> None:
        try:
            icon.notify(text, title)
        except (OSError, RuntimeError) as exc:
            log.warning("уведомление не показано: %s", exc)

    def _recording(self) -> bool:
        with self._lock:
            return self._state == "recording"

    def _has_last_transcript(self) -> bool:
        with self._lock:
            return self._has_last

    def _pause_text(self) -> str:
        with self._lock:
            return self._tr.menu_resume if self._paused else self._tr.menu_pause

    def _toggle_text(self, hotkey: str) -> str:
        with self._lock:
            state = self._state
        label = pretty_hotkey(hotkey)
        if state == "recording":
            return self._tr.menu_stop_fmt.format(hotkey=label)
        if state == "finalizing":
            return self._tr.menu_finalizing
        return self._tr.menu_start_fmt.format(hotkey=label)

    def _quit(self) -> None:
        self._blinker.stop()
        self._on_quit()
        self._icon.stop()
