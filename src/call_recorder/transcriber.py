"""Интерфейс движка распознавания и общий движок программы (ленивая загрузка, выгрузка, один поток за раз)."""
from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Callable
from typing import Protocol, cast

from call_recorder.models import Samples, Word

log = logging.getLogger("asr")


class Transcriber(Protocol):
    def transcribe(self, samples: Samples) -> list[Word]: ...


def _close_engine(engine: Transcriber | None) -> None:
    if engine is None:
        return
    close = getattr(engine, "close", None)
    if callable(close):
        try:
            cast(Callable[[], None], close)()
        except Exception:
            log.exception("не удалось закрыть движок распознавания")
    del engine
    gc.collect()


class SharedTranscriber:
    """Модель грузится по требованию; запись уже идёт, а распознавание дожидается загрузки.
    OpenVINO-пайплайн не потокобезопасен — живой созвон и дособирание старого идут по очереди.
    unload() выгружает движок и отменяет незавершённую загрузку (поколение)."""

    def __init__(self) -> None:
        self._state = threading.Lock()
        self._run_lock = threading.Lock()
        self._generation = 0
        self._ready = threading.Event()
        self._loading = True  # новый SharedTranscriber ждёт первую загрузку или ошибку
        self._engine: Transcriber | None = None
        self._error: str | None = None

    @property
    def error(self) -> str | None:
        """Почему распознавание недоступно (None — модель загружена, грузится или выгружена)."""
        with self._state:
            return self._error

    @property
    def is_loaded(self) -> bool:
        with self._state:
            return self._engine is not None and not self._loading

    def wait_ready(self, timeout: float | None = None) -> bool:
        with self._state:
            if not self._loading:
                return True
            ready = self._ready
        return ready.wait(timeout)

    def begin_load(self) -> int:
        with self._state:
            self._generation += 1
            token = self._generation
            old_ready, self._ready = self._ready, threading.Event()
            self._loading = True
            self._error = None
        old_ready.set()  # разбудить ожидавших старую загрузку: они увидят смену поколения
        return token

    def set_engine(self, engine: Transcriber, token: int | None = None) -> None:
        stale = False
        old: Transcriber | None = None
        with self._state:
            if token is not None and token != self._generation:
                stale = True
            else:
                old, self._engine = self._engine, engine
                self._loading = False
                self._error = None
                self._ready.set()
        if stale:
            _close_engine(engine)
            return
        if old is not None:
            with self._run_lock:
                _close_engine(old)

    def set_error(self, message: str, token: int | None = None) -> None:
        old: Transcriber | None = None
        with self._state:
            if token is not None and token != self._generation:
                return
            old, self._engine = self._engine, None
            self._loading = False
            self._error = message
            self._ready.set()
        if old is not None:
            with self._run_lock:
                _close_engine(old)

    def transcribe(self, samples: Samples) -> list[Word]:
        with self._state:
            generation = self._generation
            ready = self._ready
            loading = self._loading
        if loading:
            ready.wait()
        with self._run_lock:
            with self._state:
                if generation != self._generation:
                    raise RuntimeError("Распознавание выгружено или перезагружено")
                engine = self._engine
                error = self._error
            if engine is None:
                if error is not None:
                    raise RuntimeError(f"Распознавание недоступно: {error}")
                raise RuntimeError("Распознавание выгружено")
            return engine.transcribe(samples)

    def unload(self) -> None:
        with self._run_lock:
            with self._state:
                self._generation += 1
                old_ready, self._ready = self._ready, threading.Event()
                engine, self._engine = self._engine, None
                self._loading = False
                self._error = None
            old_ready.set()
        if engine is not None:
            _close_engine(engine)
            log.info("движок распознавания выгружен")


def load_engine(shared: SharedTranscriber, factory: Callable[[], Transcriber]) -> str | None:
    """Загрузить модель в общий движок; вернуть текст ошибки или None.
    Ловим любую ошибку: иначе ожидающие распознавания потоки висели бы до таймаута 600 с."""
    token = shared.begin_load()
    try:
        engine = factory()
    except Exception as exc:
        log.exception("модель распознавания не загрузилась")
        shared.set_error(str(exc), token=token)
        return str(exc)
    shared.set_engine(engine, token=token)
    del engine
    gc.collect()
    return None
