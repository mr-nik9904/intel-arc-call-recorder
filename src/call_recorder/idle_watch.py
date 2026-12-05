"""Напоминания о долгой паузе и долгой тишине, если пользователь забыл остановить запись."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol


class ActiveCall(Protocol):
    @property
    def paused(self) -> bool: ...

    @property
    def paused_since(self) -> float | None: ...

    @property
    def last_speech_at(self) -> float: ...


class InactivityMonitor:
    def __init__(self, pause_reminder_min: int, idle_silence_min: int,
                 on_pause_long: Callable[[int], None], on_silence_long: Callable[[int], None],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._pause_s = pause_reminder_min * 60.0
        self._silence_s = idle_silence_min * 60.0
        self._on_pause = on_pause_long
        self._on_silence = on_silence_long
        self._clock = clock
        self._last_pause_notified: float | None = None
        self._last_silence_notified: float | None = None
        self._seen_speech_at: float | None = None

    def reset(self) -> None:
        self._last_pause_notified = None
        self._last_silence_notified = None
        self._seen_speech_at = None

    def check(self, call: ActiveCall | None) -> None:
        if call is None:
            self.reset()
            return
        now = self._clock()
        if call.paused:
            self._last_silence_notified = None
            self._check_pause(now, call.paused_since)
            return
        self._last_pause_notified = None
        self._check_silence(now, call.last_speech_at)

    def _check_pause(self, now: float, paused_since: float | None) -> None:
        if self._pause_s <= 0 or paused_since is None:
            return
        elapsed = now - paused_since
        if elapsed < self._pause_s:
            return
        if self._last_pause_notified is None or now - self._last_pause_notified >= self._pause_s:
            self._last_pause_notified = now
            self._on_pause(int(elapsed // 60))

    def _check_silence(self, now: float, last_speech_at: float) -> None:
        if self._silence_s <= 0:
            return
        if self._seen_speech_at is not None and last_speech_at > self._seen_speech_at:
            self._last_silence_notified = None
        self._seen_speech_at = last_speech_at
        elapsed = now - last_speech_at
        if elapsed < self._silence_s:
            return
        if self._last_silence_notified is None or now - self._last_silence_notified >= self._silence_s:
            self._last_silence_notified = now
            self._on_silence(int(elapsed // 60))
