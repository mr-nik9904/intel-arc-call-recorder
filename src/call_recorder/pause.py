"""Пауза записи: что сказано на паузе, не пишется на диск и не распознаётся.

Интервалы держатся по часам записи (для глушения звука) и журналом на диске во времени созвона —
чтобы отметка «пауза» попала в текст и после падения программы.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from call_recorder.jsonl import JsonlAppender, read_jsonl

log = logging.getLogger("pause")


class PauseLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._t0 = 0.0
        self._intervals: list[tuple[float, float | None]] = []
        self._journal: JsonlAppender | None = None

    def start(self, t0: float) -> None:
        """Начало записи по тем же часам, что и время прихода звука."""
        self._t0 = t0

    @property
    def paused(self) -> bool:
        with self._lock:
            return bool(self._intervals) and self._intervals[-1][1] is None

    @property
    def paused_since(self) -> float | None:
        with self._lock:
            if self._intervals and self._intervals[-1][1] is None:
                return self._intervals[-1][0]
            return None

    def pause(self, at: float) -> bool:
        """Поставить на паузу; False — уже на паузе."""
        with self._lock:
            if self._intervals and self._intervals[-1][1] is None:
                return False
            self._intervals.append((at, None))
            self._write("pause", at)
        log.info("пауза с %.1f с", at - self._t0)
        return True

    def resume(self, at: float) -> bool:
        """Продолжить запись; False — паузы не было."""
        with self._lock:
            if not self._intervals or self._intervals[-1][1] is not None:
                return False
            self._intervals[-1] = (self._intervals[-1][0], at)
            self._write("resume", at)
        log.info("запись продолжена с %.1f с", at - self._t0)
        return True

    def covers(self, at: float) -> bool:
        """Звук, пришедший в момент `at`, записан на паузе."""
        with self._lock:
            return any(start <= at and (end is None or at < end) for start, end in self._intervals)

    def close(self) -> None:
        with self._lock:
            if self._journal is not None:
                self._journal.close()
                self._journal = None

    def _write(self, event: str, at: float) -> None:
        if self._journal is None:
            self._journal = JsonlAppender(self._path)
        self._journal.append({"event": event, "at": round(at - self._t0, 3)})


def read_pauses(path: Path, duration_s: float) -> list[tuple[float, float]]:
    """Интервалы пауз во времени созвона; незакрытая пауза (стоп или падение на паузе) длится до конца."""
    pauses: list[tuple[float, float]] = []
    opened: float | None = None
    for row in read_jsonl(path):
        at = row.get("at")
        if not isinstance(at, (int, float)):
            raise ValueError(f"{path}: нет времени в строке {row}")
        if row.get("event") == "pause" and opened is None:
            opened = float(at)
        elif row.get("event") == "resume" and opened is not None:
            pauses.append((opened, float(at)))
            opened = None
    if opened is not None:
        pauses.append((opened, max(opened, duration_s)))
    return pauses
