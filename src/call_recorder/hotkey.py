"""Глобальная горячая клавиша Windows (RegisterHotKey) в собственном потоке с очередью сообщений."""
from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable
from ctypes import wintypes

from call_recorder.errors import ConfigError

log = logging.getLogger("hotkey")
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}
_SPECIAL_KEYS: dict[str, int] = {
    "space": 0x20,
    "pause": 0x13,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "scrolllock": 0x91,
    "numlock": 0x90,
}
_WM_HOTKEY, _WM_QUIT = 0x0312, 0x0012
_HOTKEY_ID = 1


def _virtual_key(name: str) -> int:
    if len(name) == 1 and ("a" <= name <= "z" or "0" <= name <= "9"):
        return ord(name.upper())
    if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        return 0x70 + int(name[1:]) - 1
    if name in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[name]
    raise ConfigError(f"hotkey: неизвестная клавиша {name!r}")


def parse_hotkey(text: str) -> tuple[int, int]:
    """«ctrl+alt+r» → (модификаторы, виртуальный код). Нужен хотя бы один модификатор и одна клавиша."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    mods = [p for p in parts if p in _MODIFIERS]
    keys = [p for p in parts if p not in _MODIFIERS]
    if not mods or len(keys) != 1:
        raise ConfigError(f"hotkey: нужно «модификатор+клавиша», например ctrl+alt+r, а не {text!r}")
    flags = MOD_NOREPEAT
    for mod in mods:
        flags |= _MODIFIERS[mod]
    return flags, _virtual_key(keys[0])


class HotkeyListener:
    def __init__(self, text: str, on_press: Callable[[], None]) -> None:
        self._text = text
        self._mods, self._vk = parse_hotkey(text)
        self._on_press = on_press
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._error: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(5)
        if self._error is not None:
            self._thread.join(2)
            raise RuntimeError(self._error)

    def stop(self) -> None:
        if self._thread is None:
            return
        self._ready.wait(1)
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self._thread.join(2)

    def _loop(self) -> None:
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, _HOTKEY_ID, self._mods, self._vk):
            self._error = f"Горячая клавиша {self._text} занята другой программой"
            self._ready.set()
            return
        self._ready.set()
        log.info("горячая клавиша %s зарегистрирована", self._text)
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_HOTKEY:
                    self._safe_press()
        finally:
            user32.UnregisterHotKey(None, _HOTKEY_ID)

    def _safe_press(self) -> None:
        try:
            self._on_press()
        except Exception:
            log.exception("ошибка обработки горячей клавиши")
