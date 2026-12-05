"""Построчный JSON на диске: каждая строка сразу сбрасывается, обрезанная последняя строка прощается."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Mapping
from pathlib import Path

log = logging.getLogger("jsonl")
JsonDict = dict[str, object]
_FSYNC_INTERVAL_S = 10.0


def _cut_torn_tail(path: Path) -> None:
    """Обрывок последней строки (падение/отключение питания) отрезается до последнего \\n,
    иначе новая строка «приклеится» к нему и испортит файл посередине."""
    if not path.is_file():
        return
    with path.open("r+b") as f:
        data = f.read()
        if not data or data.endswith(b"\n"):
            return
        keep = data.rfind(b"\n") + 1
        f.truncate(keep)
    log.warning("%s: отрезан оборванный хвост (%d байт)", path.name, len(data) - keep)


class JsonlAppender:
    def __init__(self, path: Path, fsync_interval_s: float = _FSYNC_INTERVAL_S) -> None:
        _cut_torn_tail(path)
        self._path = path
        self._fsync_interval = fsync_interval_s
        self._last_fsync = time.monotonic()
        self._lock = threading.Lock()
        self._closed = False
        self._file = path.open("a", encoding="utf-8")

    def append(self, payload: Mapping[str, object]) -> None:
        with self._lock:
            if self._closed:
                log.warning("%s: запись после закрытия файла пропущена", self._path.name)
                return
            self._file.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._file.flush()
            now = time.monotonic()
            if now - self._last_fsync >= self._fsync_interval:
                os.fsync(self._file.fileno())
                self._last_fsync = now

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()


def read_jsonl(path: Path) -> list[JsonDict]:
    """Строки как словари; обрезанная падением последняя строка пропускается, порча в середине — ошибка."""
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").split("\n")
    rows: list[JsonDict] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("строка не объект")
        except ValueError as exc:
            # Последний элемент split без завершающего \n — строка, оборванная падением
            if number == len(lines):
                log.warning("%s: обрезанная последняя строка пропущена (%s)", path, exc)
                continue
            raise ValueError(f"{path}: повреждена строка {number}: {exc}") from exc
        rows.append(row)
    return rows
