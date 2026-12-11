"""Одна дорожка созвона: источник → шкала времени → WAV на диске + фразы в распознавание.

Колбэк звука только кладёт байты в очередь с временем прихода; вся обработка — в tick().
Ошибка устройства не останавливает запись: источник переоткрывается, разрыв добивается тишиной.
"""
from __future__ import annotations

import contextlib
import logging
import queue
from collections.abc import Callable

import numpy as np

from call_recorder.audio_source import AudioFormat, AudioSource
from call_recorder.models import Samples, SpeechChunk, Track
from call_recorder.timeline import TrackTimeline
from call_recorder.vad import Segmenter
from call_recorder.wav_writer import StreamingWavWriter

log = logging.getLogger("track")
REOPEN_INTERVAL_S = 2.0
_MAX_INCOMING = 500


class TrackPipeline:
    def __init__(self, track: Track, source_factory: Callable[[], AudioSource], wav: StreamingWavWriter,
                 segmenter: Segmenter, submit: Callable[[SpeechChunk], None], timeline: TrackTimeline,
                 clock: Callable[[], float], muted: Callable[[float], bool] | None = None) -> None:
        self._track: Track = track
        self._factory = source_factory
        self._wav = wav
        self._segmenter = segmenter
        self._submit = submit
        self._timeline = timeline
        self._clock = clock
        # Пауза: звук, пришедший в этот момент, заменяется тишиной (длина дорожки не меняется)
        self._muted = muted
        self._incoming: queue.Queue[tuple[bytes, AudioFormat, float]] = queue.Queue(maxsize=_MAX_INCOMING)
        self._source: AudioSource | None = None
        self._broken: str | None = None
        self._last_open = 0.0
        self._last_speech_at = 0.0
        self._last_signal_at = 0.0
        self._signal_peak = 0.0
        self._signal_sumsq: float = 0.0
        self._signal_samples: int = 0
        self._last_drop_log = 0.0
        self._fail_streak = 0

    @property
    def last_speech_at(self) -> float:
        return self._last_speech_at

    @property
    def last_signal_at(self) -> float:
        """Время последнего ненулевого звука (не VAD): для контроля loopback."""
        return self._last_signal_at

    @property
    def signal_peak(self) -> float:
        return self._signal_peak

    @property
    def signal_rms(self) -> float:
        """Среднеквадратичный уровень за всю дорожку: устойчив к одиночному щелчку."""
        if self._signal_samples == 0:
            return 0.0
        return float((self._signal_sumsq / self._signal_samples) ** 0.5)

    @property
    def needs_host_refresh(self) -> bool:
        """True, если устройство падает подряд без смены дефолтного ID — пора перезапустить PortAudio."""
        return self._broken is not None and self._fail_streak >= 2

    def start(self, t0: float) -> None:
        self._last_speech_at = t0
        self._timeline.start(t0)
        self._open()

    def tick(self) -> None:
        """Обработать накопленный звук, добить тишину, при необходимости переоткрыть устройство."""
        self._drain()
        if self._broken is not None and self._clock() - self._last_open >= REOPEN_INTERVAL_S:
            log.warning("%s: %s — переоткрываю устройство", self._track, self._broken)
            self._close_source()
            self._open()
        self._consume_silence(self._timeline.pad_silence_to_now())

    def suspend(self) -> None:
        """Закрыть устройство (перед перезапуском PortAudio при смене устройств)."""
        self._drain()
        self._close_source()
        # Помечаем как временно сломанную: если refresh_host упадёт и resume не дойдёт, tick переоткроет сам
        self._broken = "переключение устройств"

    def resume(self) -> None:
        self._open()

    def stop(self) -> None:
        self._close_source()
        self._drain()
        for chunk in self._segmenter.flush():
            self._submit(chunk)
        self._wav.close()

    def _enqueue(self, data: bytes, fmt: AudioFormat) -> None:
        item = (data, fmt, self._clock())
        try:
            self._incoming.put_nowait(item)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                self._incoming.get_nowait()
            with contextlib.suppress(queue.Full):
                self._incoming.put_nowait(item)
            now = self._clock()
            if now - self._last_drop_log >= 5.0:
                self._last_drop_log = now
                log.warning("%s: очередь захвата переполнена, старый кадр отброшен", self._track)

    def _open(self) -> None:
        self._last_open = self._clock()
        try:
            source = self._factory()
            fmt = source.format
            source.start(lambda data: self._enqueue(data, fmt), self._on_error)
        except (OSError, LookupError, RuntimeError) as exc:
            self._source, self._broken = None, f"устройство недоступно ({exc})"
            self._fail_streak += 1
            log.error("%s: не удалось открыть устройство: %s", self._track, exc)
            return
        self._source, self._broken = source, None
        self._fail_streak = 0
        log.info("%s: устройство открыто, %d Гц, %d кан.", self._track, fmt.rate, fmt.channels)

    def _on_error(self, message: str) -> None:
        self._broken = message
        self._fail_streak += 1

    def _close_source(self) -> None:
        if self._source is None:
            return
        try:
            self._source.stop()
        except (OSError, RuntimeError) as exc:
            log.warning("%s: ошибка при остановке устройства: %s", self._track, exc)
        self._source = None

    def _drain(self) -> None:
        while True:
            try:
                data, fmt, at = self._incoming.get_nowait()
            except queue.Empty:
                return
            gap, samples = self._timeline.push_split(data, fmt, at)
            if self._muted is not None and self._muted(at):
                self._consume_silence(gap + samples.size)
                continue
            self._consume_silence(gap)
            self._consume(samples)

    def _consume_silence(self, n_samples: int) -> None:
        if n_samples <= 0:
            return
        self._signal_samples += n_samples
        self._wav.write_silence(n_samples)
        for chunk in self._segmenter.skip_silence(n_samples):
            self._last_speech_at = self._clock()
            self._submit(chunk)

    def _consume(self, samples: Samples) -> None:
        if samples.size == 0:
            return
        peak = float(np.max(np.abs(samples)))
        self._signal_sumsq += float(np.dot(samples, samples))
        self._signal_samples += int(samples.size)
        if peak >= 1e-5:
            self._last_signal_at = self._clock()
            self._signal_peak = max(self._signal_peak, peak)
        self._wav.write(samples)
        for chunk in self._segmenter.feed(samples):
            self._last_speech_at = self._clock()
            self._submit(chunk)
