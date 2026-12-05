"""Шкала времени дорожки: звук любого формата → 16 кГц моно, выровненный по общим часам созвона.

WASAPI loopback молчит, пока ничего не играет, — без добивки тишиной таймкоды собеседников
уехали бы относительно микрофона. Часы звуковой карты могут и спешить — тогда лишнее срезается.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np
import soxr

from call_recorder.audio_source import AudioFormat
from call_recorder.models import Samples


class TrackTimeline:
    def __init__(self, clock: Callable[[], float], target_rate: int = 16000, gap_tolerance_s: float = 0.5) -> None:
        self._clock = clock
        self._rate = target_rate
        self._tolerance = gap_tolerance_s
        self._t0 = 0.0
        self._emitted = 0
        self._resampler: soxr.ResampleStream | None = None
        self._resampler_rate = 0

    @property
    def emitted_s(self) -> float:
        return self._emitted / self._rate

    def start(self, t0: float) -> None:
        self._t0 = t0

    def push(self, data: bytes, fmt: AudioFormat, at: float) -> Samples:
        """Кусок звука, пришедший в момент `at` (по тем же часам, что и t0)."""
        gap, out = self.push_split(data, fmt, at)
        if gap <= 0:
            return out
        return np.concatenate([np.zeros(gap, dtype=np.float32), out])

    def push_split(self, data: bytes, fmt: AudioFormat, at: float) -> tuple[int, Samples]:
        """Раздельно вернуть число сэмплов тишины перед куском и сам звук (защита от OOM после сна)."""
        mono = _to_mono(data, fmt)
        expected_start = at - mono.size / fmt.rate - self._t0
        drift = expected_start - self.emitted_s
        gap = round(drift * self._rate) if drift > self._tolerance else 0
        parts = self._resample(mono, fmt.rate)
        out = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        if drift < -self._tolerance:
            out = out[min(out.size, round(-drift * self._rate)):]
        self._emitted += gap + out.size
        return gap, out

    def pad_silence_to_now(self) -> int:
        """Сколько сэмплов тишины нужно добить до текущего момента минус допуск (без аллокации)."""
        gap = self._clock() - self._t0 - self._tolerance - self.emitted_s
        if gap <= 0:
            return 0
        count = round(gap * self._rate)
        self._emitted += count
        return count

    def pad_to_now(self) -> Samples:
        """Нули до текущего момента минус допуск — когда источник давно ничего не присылал."""
        count = self.pad_silence_to_now()
        if count <= 0:
            return np.zeros(0, dtype=np.float32)
        return np.zeros(count, dtype=np.float32)

    def _resample(self, mono: Samples, rate: int) -> list[Samples]:
        if rate == self._rate:
            return [mono]
        parts: list[Samples] = []
        if self._resampler is not None and self._resampler_rate != rate:
            # Смена устройства/частоты: дожать хвост старого ресемплера
            parts.append(self._resampler.resample_chunk(np.zeros(0, dtype=np.float32), last=True))
            self._resampler = None
        if self._resampler is None:
            self._resampler = soxr.ResampleStream(rate, self._rate, 1, dtype="float32")
            self._resampler_rate = rate
        parts.append(self._resampler.resample_chunk(mono))
        return parts


def _to_mono(data: bytes, fmt: AudioFormat) -> Samples:
    if fmt.sample_format == "int16":
        frames = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
    else:
        frames = np.frombuffer(data, dtype="<f4").astype(np.float32)
    usable = frames.size - frames.size % fmt.channels
    if usable == 0:
        return np.zeros(0, dtype=np.float32)
    matrix = frames[:usable].reshape(-1, fmt.channels)
    if fmt.channels <= 2:
        return matrix.mean(axis=1, dtype=np.float32)
    # 5.1/7.1 loopback: пустые тылы/LFE не должны затушивать речь в активных каналах
    active = np.max(np.abs(matrix), axis=0) > 1e-6
    if not np.any(active):
        return np.zeros(matrix.shape[0], dtype=np.float32)
    return matrix[:, active].mean(axis=1, dtype=np.float32)
