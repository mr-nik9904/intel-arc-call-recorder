"""Глобальная горячая клавиша: разбор строки и регистрация в Windows."""
import pytest

from call_recorder.config import ConfigError
from call_recorder.hotkey import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, HotkeyListener, parse_hotkey


def test_parse_default_hotkey() -> None:
    assert parse_hotkey("ctrl+alt+r") == (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x52)


def test_parse_function_key_and_case() -> None:
    assert parse_hotkey(" Ctrl + Shift + F9 ") == (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x78)


@pytest.mark.parametrize("text", ["ctrl+мяу", "r", "ctrl+alt", "ctrl+a+b", ""])
def test_parse_rejects_garbage(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_hotkey(text)


def test_hotkey_registers_and_busy_combo_reported() -> None:
    first = HotkeyListener("ctrl+alt+shift+f24", lambda: None)
    first.start()
    try:
        second = HotkeyListener("ctrl+alt+shift+f24", lambda: None)
        with pytest.raises(RuntimeError, match="занята"):
            second.start()
    finally:
        first.stop()
    again = HotkeyListener("ctrl+alt+shift+f24", lambda: None)
    again.start()
    again.stop()


@pytest.mark.parametrize(("text", "expected_vk"), [
    ("ctrl+alt+space", 0x20),
    ("ctrl+alt+pause", 0x13),
    ("ctrl+alt+insert", 0x2D),
    ("ctrl+alt+printscreen", 0x2C),
])
def test_parse_special_keys(text: str, expected_vk: int) -> None:
    _, vk = parse_hotkey(text)
    assert vk == expected_vk


def test_stop_before_start_is_noop() -> None:
    listener = HotkeyListener("ctrl+alt+r", lambda: None)
    listener.stop()
