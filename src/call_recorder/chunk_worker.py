"""Фоновый поток, обрабатывающий куски речи по очереди (распознавание, эмбеддинги голоса)."""
from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

from call_recorder.cpu_budget import lower_current_thread_priority
from call_recorder.models import SpeechChunk

log = logging.getLogger("worker")


class ChunkWorker:
    def __init__(self, name: str, handle: Callable[[SpeechChunk], None]) -> None:
        self._name = name
        self._handle = handle
        self._queue: queue.Queue[SpeechChunk | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name=f"worker-{name}", daemon=True)
        self._lock = threading.Lock()
        self._in_progress = 0
        self._failed = 0

    @property
    def pending(self) -> int:
        with self._lock:
            return self._queue.qsize() + self._in_progress

    @property
    def failed(self) -> int:
        with self._lock:
            return self._failed

    def start(self) -> None:
        self._thread.start()

    def submit(self, chunk: SpeechChunk) -> None:
        self._queue.put(chunk)

    def finish(self, timeout_s: float) -> bool:
        """Дообработать очередь и остановить поток; False — не успели за timeout_s."""
        self._queue.put(None)
        self._thread.join(timeout_s)
        if self._thread.is_alive():
            log.error("%s: очередь не обработана за %.0f с, осталось %d", self._name, timeout_s, self.pending)
            return False
        return True

    def _run(self) -> None:
        lower_current_thread_priority()
        while True:
            chunk = self._queue.get()
            if chunk is None:
                return
            with self._lock:
                self._in_progress = 1
            try:
                self._handle(chunk)
            except Exception:
                log.exception("%s: сбой на куске %s %.1f с", self._name, chunk.track, chunk.start)
                with self._lock:
                    self._failed += 1
            finally:
                with self._lock:
                    self._in_progress = 0
