"""Одна дорожка созвона: источник → шкала времени → WAV на диске + фразы в распознавание.

Колбэк звука только кладёт байты в очередь с временем прихода; вся обработка — в tick().
Ошибка устройства не останавливает запись: источник переоткрывается, разрыв добивается тишиной.
"""
from __future__ import annotations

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
        self._incoming: queue.SimpleQueue[tuple[bytes, AudioFormat, float]] = queue.SimpleQueue()
        self._source: AudioSource | None = None
        self._broken: str | None = None
        self._last_open = 0.0

    def start(self, t0: float) -> None:
        self._timeline.start(t0)
        self._open()

    def tick(self) -> None:
        """Обработать накопленный звук, добить тишину, при необходимости переоткрыть устройство."""
        self._drain()
        if self._broken is not None and self._clock() - self._last_open >= REOPEN_INTERVAL_S:
            log.warning("%s: %s — переоткрываю устройство", self._track, self._broken)
            self._close_source()
            self._open()
        self._consume(self._timeline.pad_to_now())

    def suspend(self) -> None:
        """Закрыть устройство (перед перезапуском PortAudio при смене устройств)."""
        self._drain()
        self._close_source()

    def resume(self) -> None:
        self._open()

    def stop(self) -> None:
        self._close_source()
        self._drain()
        for chunk in self._segmenter.flush():
            self._submit(chunk)
        self._wav.close()

    def _open(self) -> None:
        self._last_open = self._clock()
        try:
            source = self._factory()
            fmt = source.format
            source.start(lambda data: self._incoming.put((data, fmt, self._clock())), self._on_error)
        except (OSError, LookupError, RuntimeError) as exc:
            self._source, self._broken = None, f"устройство недоступно ({exc})"
            log.error("%s: не удалось открыть устройство: %s", self._track, exc)
            return
        self._source, self._broken = source, None
        log.info("%s: устройство открыто, %d Гц, %d кан.", self._track, fmt.rate, fmt.channels)

    def _on_error(self, message: str) -> None:
        self._broken = message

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
            samples = self._timeline.push(data, fmt, at)
            if self._muted is not None and self._muted(at):
                samples = np.zeros_like(samples)
            self._consume(samples)

    def _consume(self, samples: Samples) -> None:
        if samples.size == 0:
            return
        self._wav.write(samples)
        for chunk in self._segmenter.feed(samples):
            self._submit(chunk)
