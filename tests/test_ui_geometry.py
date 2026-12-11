"""Геометрия карточки и таймер: отрицательные мониторы, края рабочей области, часы."""
from __future__ import annotations

from call_recorder.hotkeys import pretty_hotkey
from call_recorder.live_window import format_clock
from call_recorder.ui_card import clamp_position


def test_window_keeps_margin_on_negative_monitor() -> None:
    area = (-1920, 0, 0, 1080)
    assert clamp_position(-2500, -100, 880, 860, area, 48) == (-1872, 48)


def test_window_does_not_leave_right_or_bottom_edge() -> None:
    area = (0, 0, 1920, 1080)
    assert clamp_position(5000, 5000, 880, 860, area, 24) == (1016, 196)


def test_window_inside_area_stays_untouched() -> None:
    area = (100, 50, 900, 650)
    assert clamp_position(300, 150, 440, 430, area, 0) == (300, 150)


def test_clock_formats_minutes_and_hours() -> None:
    assert format_clock(0) == "00:00"
    assert format_clock(65.9) == "01:05"
    assert format_clock(3661) == "1:01:01"


def test_hotkey_is_human_readable() -> None:
    assert pretty_hotkey("ctrl+alt+r") == "Ctrl+Alt+R"
    assert pretty_hotkey("f8") == "F8"
    assert pretty_hotkey("ctrl+shift+space") == "Ctrl+Shift+Space"
