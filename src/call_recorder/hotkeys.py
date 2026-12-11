"""Человекочитаемая запись горячей клавиши для меню и live-окна."""
from __future__ import annotations

_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win",
          "space": "Space", "esc": "Esc", "tab": "Tab", "enter": "Enter"}


def pretty_hotkey(hotkey: str) -> str:
    return "+".join(_NAMES.get(part.lower(), part.upper() if len(part) == 1 else part.capitalize())
                    for part in hotkey.split("+"))
