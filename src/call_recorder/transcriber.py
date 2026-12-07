"""Интерфейс движка распознавания и общий движок программы (ленивая загрузка, один поток за раз)."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Protocol

from call_recorder.models import Samples, Word

log = logging.getLogger("asr")


class Transcriber(Protocol):
    def transcribe(self, samples: Samples) -> list[Word]: ...


class SharedTranscriber:
    """Модель грузится ~20 с в фоне; запись уже идёт, а распознавание дожидается загрузки.
    OpenVINO-пайплайн не потокобезопасен — живой созвон и дособирание старого идут по очереди."""

    def __init__(self) -> None:
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._engine: Transcriber | None = None
        self._error: str | None = None

    @property
    def error(self) -> str | None:
        """Почему распознавание недоступно (None — модель загружена или ещё грузится)."""
        return self._error

    def set_engine(self, engine: Transcriber) -> None:
        self._error = None
        self._engine = engine
        self._ready.set()

    def set_error(self, message: str) -> None:
        self._error = message
        self._ready.set()

    def transcribe(self, samples: Samples) -> list[Word]:
        self._ready.wait()
        if self._engine is None:
            raise RuntimeError(f"Распознавание недоступно: {self._error}")
        with self._lock:
            return self._engine.transcribe(samples)


def load_engine(shared: SharedTranscriber, factory: Callable[[], Transcriber]) -> str | None:
    """Загрузить модель в общий движок; вернуть текст ошибки или None.
    Ловим любую ошибку: иначе ожидающие распознавания потоки висели бы до таймаута 600 с."""
    try:
        shared.set_engine(factory())
    except Exception as exc:
        log.exception("модель распознавания не загрузилась")
        shared.set_error(str(exc))
        return str(exc)
    return None
