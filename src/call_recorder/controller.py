"""Состояние программы по одной клавише. Созвон самостоятелен: следующий можно начать,
пока прошлый собирается; нажатия во время запуска записи игнорируются."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Literal

log = logging.getLogger("controller")
ControllerState = Literal["idle", "recording", "finalizing"]
DEBOUNCE_S = 1.0


class Controller[T]:
    def __init__(self, start_recording: Callable[[], T], stop_recording: Callable[[T], None],
                 on_state: Callable[[ControllerState], None], on_error: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._start = start_recording
        self._stop = stop_recording
        self._on_state = on_state
        self._on_error = on_error
        self._clock = clock
        self._lock = threading.Condition()
        self._notify_lock = threading.Lock()
        self._current: T | None = None
        self._starting = False
        self._finalizing = 0
        self._shown: ControllerState = "idle"
        self._pressed_at = -DEBOUNCE_S

    @property
    def state(self) -> ControllerState:
        with self._lock:
            return self._compute()

    def current(self) -> T | None:
        with self._lock:
            return self._current

    def toggle(self) -> None:
        with self._lock:
            if self._clock() - self._pressed_at < DEBOUNCE_S or self._starting:
                log.info("нажатие пропущено (дребезг или запись ещё запускается)")
                return
            self._pressed_at = self._clock()
            call, self._current = self._current, None
            if call is None:
                self._starting = True
            else:
                self._finalizing += 1
        self._publish()
        if call is None:
            self._run_start()
        else:
            threading.Thread(target=self._run_stop, args=(call,), name="finalize", daemon=True).start()

    def wait_idle(self, timeout_s: float) -> bool:
        with self._lock:
            return self._lock.wait_for(lambda: self._compute() == "idle", timeout_s)

    def wait_started(self, timeout_s: float) -> bool:
        """Дождаться завершения запуска записи (успешного или с ошибкой); False — не успели."""
        with self._lock:
            return self._lock.wait_for(lambda: not self._starting, timeout_s)

    def _run_start(self) -> None:
        try:
            call = self._start()
        except Exception as exc:
            log.exception("не удалось начать запись")
            with self._lock:
                self._starting = False
            self._publish()
            self._on_error(str(exc))
            return
        with self._lock:
            self._current, self._starting = call, False
        self._publish()

    def _run_stop(self, call: T) -> None:
        try:
            self._stop(call)
        finally:
            with self._lock:
                self._finalizing -= 1
                self._lock.notify_all()
            self._publish()

    def _compute(self) -> ControllerState:
        if self._starting or self._current is not None:
            return "recording"
        return "finalizing" if self._finalizing else "idle"

    def _publish(self) -> None:
        """Сообщить о смене состояния один раз на смену; _on_state вызывается без удержания _lock."""
        with self._notify_lock:
            with self._lock:
                state = self._compute()
                changed = state != self._shown
                if changed:
                    self._shown = state
                self._lock.notify_all()
            if changed:
                self._on_state(state)
