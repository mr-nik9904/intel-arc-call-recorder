"""Запись созвона: две дорожки на общих часах и тикер, который их обрабатывает."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from call_recorder.pause import PauseLog
from call_recorder.track_pipeline import TrackPipeline

log = logging.getLogger("recorder")


class Recorder:
    def __init__(self, mic: TrackPipeline, sys: TrackPipeline, clock: Callable[[], float],
                 tick_s: float = 0.25, device_changed: Callable[[], bool] | None = None,
                 refresh_host: Callable[[], None] | None = None, pauses: PauseLog | None = None) -> None:
        self._tracks = (mic, sys)
        self._device_changed = device_changed
        self._refresh_host = refresh_host
        self._pauses = pauses
        self._clock = clock
        self._tick_s = tick_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = 0.0

    @property
    def is_recording(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Запись уже запущена")
        self._t0 = self._clock()
        if self._pauses is not None:
            self._pauses.start(self._t0)
        for track in self._tracks:
            track.start(self._t0)
        self._thread = threading.Thread(target=self._run, name="recorder-ticker", daemon=True)
        self._thread.start()
        log.info("запись начата")

    def stop(self) -> float:
        """Остановить запись, дописать файлы; вернуть длительность в секундах."""
        if self._thread is None:
            raise RuntimeError("Запись не запущена")
        self._stop.set()
        self._thread.join()
        duration = self._clock() - self._t0
        for track in self._tracks:
            track.tick()
            track.stop()
        if self._pauses is not None:
            self._pauses.close()
        log.info("запись остановлена, %.1f с", duration)
        return duration

    @property
    def paused(self) -> bool:
        return self._pauses is not None and self._pauses.paused

    @property
    def paused_since(self) -> float | None:
        return self._pauses.paused_since if self._pauses is not None else None

    @property
    def last_speech_at(self) -> float:
        return max(track.last_speech_at for track in self._tracks)

    @property
    def started_at(self) -> float:
        return self._t0

    def toggle_pause(self) -> bool:
        """Пауза ↔ продолжение; вернуть True, если запись теперь на паузе."""
        if self._pauses is None or not self.is_recording:
            raise RuntimeError("Пауза недоступна: запись не идёт")
        if self._pauses.paused:
            self._pauses.resume(self._clock())
            return False
        self._pauses.pause(self._clock())
        return True

    def _run(self) -> None:
        while not self._stop.wait(self._tick_s):
            try:
                changed = (self._device_changed is not None and not self.paused
                           and self._device_changed())
                if changed or (self._refresh_host is not None and any(t.needs_host_refresh for t in self._tracks)):
                    self._switch_devices()
            except Exception:
                log.exception("сбой переключения устройств, запись продолжается")
            for track in self._tracks:
                try:
                    track.tick()
                except Exception:
                    log.exception("сбой обработки дорожки, запись продолжается")

    def _switch_devices(self) -> None:
        """PortAudio видит новые устройства только после перезапуска — закрыть обе дорожки, перезапустить, открыть."""
        for track in self._tracks:
            track.suspend()
        try:
            if self._refresh_host is not None:
                self._refresh_host()
        except Exception:
            log.exception("сбой перезапуска PortAudio, пробую переоткрыть дорожки")
        finally:
            for track in self._tracks:
                track.resume()
        log.info("дорожки переоткрыты после обновления устройств")
