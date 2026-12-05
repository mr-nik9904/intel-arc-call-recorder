"""Обработчик куска для воркера: распознать и сохранить сегмент с таймкодами созвона."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping

import numpy as np

from call_recorder.models import AsrSegment, SpeechChunk, Track, Word
from call_recorder.segment_store import SegmentStore
from call_recorder.transcriber import Transcriber

log = logging.getLogger("asr")
# −46 дБ: тише этого — фон комнаты, остаток эха, щелчки клавиш (живые прогоны: 0.0008–0.0036,
# Whisper писал «Спасибо.»). Громкость живой речи в этот микрофон не замерена — порог в config.toml
MIN_SPEECH_RMS = 0.005


class QuietCounter:
    """Сколько кусков каждой дорожки отброшено как тишина — чтобы слишком тихий микрофон не терялся молча."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._quiet: dict[Track, int] = {"mic": 0, "sys": 0}
        self._total: dict[Track, int] = {"mic": 0, "sys": 0}

    def count(self, track: Track, quiet: bool) -> None:
        with self._lock:
            self._total[track] += 1
            self._quiet[track] += int(quiet)

    def quiet(self, track: Track) -> int:
        with self._lock:
            return self._quiet[track]

    def total(self, track: Track) -> int:
        with self._lock:
            return self._total[track]

    def all_quiet(self, track: Track) -> bool:
        with self._lock:
            return self._total[track] > 0 and self._quiet[track] == self._total[track]


def make_asr_handler(transcriber: Transcriber, store: SegmentStore,
                     min_rms: float | Mapping[Track, float] = MIN_SPEECH_RMS,
                     counter: QuietCounter | None = None) -> Callable[[SpeechChunk], None]:
    def _gate(track: Track) -> float:
        return float(min_rms[track]) if isinstance(min_rms, Mapping) else float(min_rms)

    def handle(chunk: SpeechChunk) -> None:
        gate = _gate(chunk.track)
        rms = float(np.sqrt(np.mean(np.square(chunk.samples)))) if chunk.samples.size else 0.0
        quiet = rms < gate
        if counter is not None:
            counter.count(chunk.track, quiet)
        if quiet:
            log.info("%s %.1f с: слишком тихо (rms %.4f < %.4f) — не распознаю", chunk.track, chunk.start, rms, gate)
            return
        words = transcriber.transcribe(chunk.samples)
        if not words:
            return
        shifted = tuple(Word(chunk.start + w.start, chunk.start + w.end, w.text) for w in words)
        end = chunk.start + chunk.samples.size / 16000
        store.append(AsrSegment(chunk.track, chunk.start, end, shifted))

    return handle
