"""Открытие настроек/логов: fallback, если у .toml нет ассоциации в Windows."""
from __future__ import annotations

from pathlib import Path

import pytest

from call_recorder import shell_open


def test_falls_back_to_notepad_when_association_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    path = tmp_path / "config.toml"
    path.write_text("x = 1\n", encoding="utf-8")
    launched: list[list[str]] = []

    def fail_startfile(target: Path) -> None:
        raise OSError("no association")

    monkeypatch.setattr(shell_open.os, "startfile", fail_startfile)
    monkeypatch.setattr(shell_open.subprocess, "Popen", lambda command: launched.append(list(command)))
    shell_open.open_path(path)
    assert launched == [["notepad.exe", str(path)]]


def test_folder_falls_back_to_explorer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    launched: list[list[str]] = []

    def fail_startfile(target: Path) -> None:
        raise OSError("no association")

    monkeypatch.setattr(shell_open.os, "startfile", fail_startfile)
    monkeypatch.setattr(shell_open.subprocess, "Popen", lambda command: launched.append(list(command)))
    shell_open.open_path(tmp_path)
    assert launched == [["explorer.exe", str(tmp_path)]]
