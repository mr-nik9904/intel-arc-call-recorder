"""Уведомления TrayIcon до и после старта цикла pystray."""
from __future__ import annotations

from typing import Any

import pytest

from call_recorder import tray as tray_mod


class _SetupIcon:
    def __init__(self, name: str, icon: Any, title: str, menu: Any) -> None:
        self.icon = icon
        self.title = title
        self.menu = menu
        self.visible = False
        self.notifications: list[tuple[str, str]] = []

    def run(self, setup: Any = None) -> None:
        if setup is not None:
            setup(self)

    def stop(self) -> None:
        pass

    def update_menu(self) -> None:
        pass

    def notify(self, text: str, title: str) -> None:
        self.notifications.append((title, text))


def test_notifications_before_setup_are_flushed_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tray_mod.pystray, "Icon", _SetupIcon)
    tray = tray_mod.TrayIcon(
        "ctrl+alt+r", lambda: None, lambda: None, lambda: None, lambda: None,
        lambda: None, ui_lang="ru",
    )
    tray.notify("до старта", "первое")
    assert tray._icon.notifications == []
    tray.run()
    assert tray._icon.visible is True
    assert tray._icon.notifications == [("до старта", "первое")]
    tray.notify("после старта", "второе")
    assert tray._icon.notifications[-1] == ("после старта", "второе")


def test_warning_icon_overrides_state_and_restores_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tray_mod.pystray, "Icon", _SetupIcon)
    tray = tray_mod.TrayIcon(
        "ctrl+alt+r", lambda: None, lambda: None, lambda: None, lambda: None,
        lambda: None, ui_lang="ru",
    )
    tray.set_state("recording")
    assert tray._icon.title == "Call Recorder — идёт запись"
    tray.set_warning("Call Recorder — НЕТ ЗВУКА СОБЕСЕДНИКОВ")
    assert tray._icon.title == "Call Recorder — НЕТ ЗВУКА СОБЕСЕДНИКОВ"
    tray.set_warning(None)
    assert tray._icon.title == "Call Recorder — идёт запись"
