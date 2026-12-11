"""Живая защита созвона: переключение loopback на звучащее устройство и предупреждения."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence

from call_recorder.audio_route import (
    MIN_PEAK,
    RenderDevice,
    default_render_ids,
    foreground_pid,
    is_meeting_process,
    probe_render_devices,
    select_device,
)

log = logging.getLogger("route")
MIC_RECENT_S = 10.0
SWITCH_COOLDOWN_S = 5.0


class AudioGuard:
    """Раз в пару секунд сверяет loopback с реальными пиками всех устройств вывода."""

    def __init__(
        self,
        explicit_hint: str = "",
        *,
        probe: Callable[[], Sequence[RenderDevice]] = probe_render_devices,
        defaults: Callable[[], frozenset[str]] = default_render_ids,
        preferred_pids: frozenset[int] | None = None,
        on_switch: Callable[[RenderDevice], None] | None = None,
        on_silent: Callable[[RenderDevice | None], None] | None = None,
        on_warning: Callable[[bool], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        interval_s: float = 2.0,
        stale_s: float = 5.0,
        silence_s: float = 90.0,
        min_peak: float = MIN_PEAK,
    ) -> None:
        self._probe = probe
        self._defaults = defaults
        self._explicit_hint = explicit_hint
        self._preferred = preferred_pids
        self._on_switch = on_switch
        self._on_silent = on_silent
        self._on_warning = on_warning
        self._clock = clock
        self._interval = interval_s
        self._stale = stale_s
        self._silence = silence_s
        self._min_peak = min_peak
        self._lock = threading.Lock()
        self._current: RenderDevice | None = None
        self._hint = explicit_hint
        self._started_at = 0.0
        self._last_check = float("-inf")
        self._last_switch = float("-inf")
        self._sys_signal: Callable[[], float] | None = None
        self._mic_signal: Callable[[], float] | None = None
        self._warned_stale = False
        self._warned_silent = False
        self._warning = False

    def start(self) -> str:
        """Выбрать устройство до открытия дорожки; вернуть подсказку для PyAudioSource."""
        self._started_at = self._clock()
        preferred = self._preferred
        if preferred is None:
            pid = foreground_pid()
            preferred = frozenset({pid}) if pid is not None else frozenset()
        try:
            devices = self._probe()
            chosen = self._choose(devices, preferred)
        except Exception as exc:  # COM/pycaw отдают разные типы ошибок
            log.warning("не удалось выбрать устройство собеседников: %s", exc)
            return self.current_hint()
        if chosen is not None:
            self._set_current(chosen)
            log.info("собеседники: выбрано «%s» (пик %.4f; %s)", chosen.name, chosen.peak, self._describe(chosen))
        return self.current_hint()

    @staticmethod
    def _describe(device: RenderDevice) -> str:
        sessions = ", ".join(f"{s.process or '?'}:{'active' if s.active else 'idle'}"
                             for s in device.sessions if s.pid != 0)
        return f"сессии: {sessions or 'нет'}"

    def bind(self, sys_signal: Callable[[], float], mic_signal: Callable[[], float]) -> None:
        """Подключить метки последнего реального сигнала дорожек."""
        self._sys_signal = sys_signal
        self._mic_signal = mic_signal

    def current_hint(self) -> str:
        with self._lock:
            return self._hint

    def changed(self) -> bool:
        """True — нужно переоткрыть дорожки: нашёлся более подходящий источник звука."""
        now = self._clock()
        if now - self._last_check < self._interval:
            return False
        self._last_check = now
        try:
            devices = self._probe()
        except Exception as exc:
            log.warning("не удалось проверить устройства вывода: %s", exc)
            return False
        current = self._find_current(devices)
        current_peak = current.peak if current is not None else 0.0
        current_id = current.id if current is not None else None
        meeting_here = current is not None and self._meeting_active(current)
        signal = max(devices, key=lambda d: d.peak, default=None)
        if (signal is not None and signal.peak >= self._min_peak
                and signal.id != current_id and current_peak < self._min_peak):
            self._switch(signal)
            return True
        best = self._choose(devices, frozenset())
        if (best is not None and best.id != current_id
                and (current is None or (not meeting_here and current_peak < self._min_peak
                                         and self._has_activity(best)))):
            self._switch(best)
            return True
        return self._check_silence(current, now)

    def _meeting_active(self, device: RenderDevice) -> bool:
        return any(s.active and is_meeting_process(s.process) for s in device.sessions)

    def _choose(self, devices: Sequence[RenderDevice], preferred: frozenset[int]) -> RenderDevice | None:
        defaults = self._defaults()
        if self._explicit_hint:
            match = next((d for d in devices if self._explicit_hint.casefold() in d.name.casefold()), None)
            if match is not None:
                return match
        return select_device(devices, default_ids=defaults, preferred_pids=preferred, min_peak=self._min_peak)

    def _has_activity(self, device: RenderDevice) -> bool:
        if device.peak >= self._min_peak:
            return True
        return any(s.active for s in device.sessions if s.pid != 0)

    def _find_current(self, devices: Sequence[RenderDevice]) -> RenderDevice | None:
        with self._lock:
            current_id = self._current.id if self._current is not None else None
        return next((d for d in devices if d.id == current_id), None)

    def _set_current(self, device: RenderDevice) -> None:
        with self._lock:
            self._current = device
            self._hint = device.name

    def _switch(self, device: RenderDevice) -> None:
        self._set_current(device)
        self._last_switch = self._clock()
        log.warning("собеседники: переключаю на «%s» (пик %.4f; %s)", device.name, device.peak,
                    self._describe(device))
        if self._on_switch is not None:
            self._on_switch(device)

    def _check_silence(self, current: RenderDevice | None, now: float) -> bool:
        if self._sys_signal is None or self._mic_signal is None:
            return False
        signal_at = max(self._started_at, self._sys_signal())
        age = now - signal_at
        if current is not None and current.peak >= self._min_peak and age >= self._stale:
            if not self._warned_stale:
                self._warned_stale = True
                self._set_warning(True)
                log.warning("собеседники: звук идёт на «%s», но loopback пуст", current.name)
                if self._on_silent is not None:
                    self._on_silent(current)
                if now - self._last_switch >= SWITCH_COOLDOWN_S:
                    self._last_switch = now
                    return True
            return False
        mic_recent = now - self._mic_signal() <= MIC_RECENT_S
        if (current is not None and current.peak < self._min_peak and age >= self._silence
                and mic_recent and not self._warned_silent):
            self._warned_silent = True
            self._set_warning(True)
            log.warning("собеседники: нет звука уже %.0f с — проверьте устройство вывода", age)
            if self._on_silent is not None:
                self._on_silent(None)
        if age < self._stale:
            self._warned_stale = False
            self._warned_silent = False
            self._set_warning(False)
        return False

    def _set_warning(self, active: bool) -> None:
        if active == self._warning:
            return
        self._warning = active
        if self._on_warning is not None:
            self._on_warning(active)
