"""Значок в трее: состояние записи, меню и уведомления Windows."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import pystray
from PIL import Image, ImageDraw

from call_recorder.controller import ControllerState

log = logging.getLogger("tray")
# Цвет значка по состоянию: ожидание / запись / обработка
_COLORS: dict[ControllerState, tuple[int, int, int]] = {
    "idle": (148, 163, 184), "recording": (239, 68, 68), "finalizing": (245, 158, 11)}
_TITLES: dict[ControllerState, str] = {
    "idle": "Call Recorder — ожидание", "recording": "Call Recorder — идёт запись",
    "finalizing": "Call Recorder — собираю расшифровку"}
_PAUSED_TITLE = "Call Recorder — пауза"
BLINK_S = 0.5


def _icon(state: ControllerState) -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=(15, 23, 42, 255))
    draw.ellipse((16, 16, 48, 48), fill=(*_COLORS[state], 255))
    return image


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
        frames = (_icon("idle"), _icon("recording"))
        lit = 0
        while not stop.wait(BLINK_S):
            self._show(frames[lit])
            lit ^= 1


class TrayIcon:
    def __init__(self, hotkey: str, on_toggle: Callable[[], None], on_pause: Callable[[], None],
                 on_open_last: Callable[[], None], on_open_folder: Callable[[], None],
                 on_quit: Callable[[], None]) -> None:
        self._state: ControllerState = "idle"
        self._paused = False
        self._has_last = False
        self._on_quit = on_quit
        self._lock = threading.Lock()
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self._toggle_text(hotkey), lambda: on_toggle(), default=True),
            pystray.MenuItem(lambda item: self._pause_text(), lambda: on_pause(),
                             visible=lambda item: self._recording()),
            pystray.MenuItem("Открыть последнюю расшифровку", lambda: on_open_last(),
                             enabled=lambda item: self._has_last_transcript()),
            pystray.MenuItem("Папка записей", lambda: on_open_folder()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", self._quit),
        )
        self._icon = pystray.Icon("call-recorder", _icon("idle"), _TITLES["idle"], menu)
        self._blinker = _Blinker(self._show)

    def run(self) -> None:
        """Блокирует поток до «Выхода»."""
        self._icon.run()

    def set_state(self, state: ControllerState) -> None:
        with self._lock:
            self._state = state
            if state != "recording":
                self._paused = False
            self._redraw()

    def set_paused(self, paused: bool) -> None:
        """Пауза: значок мигает красным и серым, в меню — «Продолжить запись»."""
        with self._lock:
            self._paused = paused and self._state == "recording"
            self._redraw()

    def _redraw(self) -> None:
        if self._paused:
            self._blinker.start()
            self._icon.title = _PAUSED_TITLE
        else:
            self._blinker.stop()
            self._icon.icon = _icon(self._state)
            self._icon.title = _TITLES[self._state]
        self._icon.update_menu()

    def _show(self, image: Image.Image) -> None:
        with self._lock:
            if self._paused:
                self._icon.icon = image

    def set_has_last(self, value: bool) -> None:
        with self._lock:
            self._has_last = value
        self._icon.update_menu()

    def notify(self, title: str, text: str) -> None:
        log.info("уведомление: %s — %s", title, text)
        try:
            self._icon.notify(text, title)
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
            return "Продолжить запись" if self._paused else "Пауза"

    def _toggle_text(self, hotkey: str) -> str:
        with self._lock:
            state = self._state
        if state == "recording":
            return f"Остановить запись ({hotkey})"
        if state == "finalizing":
            return "Собираю расшифровку…"
        return f"Начать запись ({hotkey})"

    def _quit(self) -> None:
        self._blinker.stop()
        self._on_quit()
        self._icon.stop()
