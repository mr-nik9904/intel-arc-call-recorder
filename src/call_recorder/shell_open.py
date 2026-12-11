"""Открыть файл или папку в Windows; если ассоциация не настроена — notepad/explorer."""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("shell")


def open_path(path: Path) -> None:
    try:
        os.startfile(path)
        return
    except OSError as exc:
        log.warning("не удалось открыть %s через ассоциацию: %s", path, exc)
    command = ["explorer.exe", str(path)] if path.is_dir() else ["notepad.exe", str(path)]
    try:
        subprocess.Popen(command)
    except OSError as exc:
        log.error("не удалось запустить %s: %s", command[0], exc)
