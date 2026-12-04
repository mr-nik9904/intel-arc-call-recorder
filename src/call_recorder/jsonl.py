"""Построчный JSON на диске: каждая строка сразу сбрасывается, обрезанная последняя строка прощается."""
from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from pathlib import Path

log = logging.getLogger("jsonl")
JsonDict = dict[str, object]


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
    def __init__(self, path: Path) -> None:
        _cut_torn_tail(path)
        self._file = path.open("a", encoding="utf-8")

    def append(self, payload: Mapping[str, object]) -> None:
        self._file.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._file.flush()
        os.fsync(self._file.fileno())

    def close(self) -> None:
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
