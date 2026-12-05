"""Нарезка дорожки на фразы детектором речи Silero (sherpa-onnx)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import sherpa_onnx

from call_recorder.models import Samples, SpeechChunk, Track

# Куски не длиннее 20 с — всегда меньше 30-секундного окна Whisper
_MAX_SPEECH_S = 20.0
_WINDOW = 512
_DITHER = 1e-4
_FLUSH_SILENCE_S = 2.0


class Segmenter:
    def __init__(self, track: Track, model_path: Path, sample_rate: int = 16000) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"Нет модели VAD: {model_path}")
        self._track: Track = track
        self._rate = sample_rate
        config = sherpa_onnx.VadModelConfig(
            silero_vad=sherpa_onnx.SileroVadModelConfig(
                model=str(model_path),
                threshold=0.5,
                min_silence_duration=0.5,
                min_speech_duration=0.25,
                max_speech_duration=_MAX_SPEECH_S,
                window_size=_WINDOW,
            ),
            sample_rate=sample_rate,
            num_threads=1,
        )
        if not config.validate():
            raise ValueError(f"Некорректная конфигурация VAD: {config}")
        self._vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=120)
        self._rng = np.random.default_rng(0)
        self._skipped_samples = 0

    def feed(self, samples: Samples) -> list[SpeechChunk]:
        # VAD sherpa-onnx сбивается на больших кусках (замер: 1 с — начало фразы съезжает на 0.6 с,
        # целый файл — фраза теряется), поэтому подаём ровно окнами Silero
        # Loopback отдаёт ровные цифровые нули, пока ничего не играет; на них Silero «засыпает»
        # и пропускает первую короткую фразу. Неслышный шум (-80 дБ) держит его в рабочем режиме.
        dithered = samples + self._rng.normal(0.0, _DITHER, samples.size).astype(np.float32)
        chunks: list[SpeechChunk] = []
        for i in range(0, dithered.size, _WINDOW):
            self._vad.accept_waveform(dithered[i : i + _WINDOW])
            chunks.extend(self._drain())
        return chunks

    def skip_silence(self, n_samples: int) -> list[SpeechChunk]:
        """Продвинуть тишину без прогона многочасовых нулей (после сна) через Silero ONNX."""
        if n_samples <= 0:
            return []
        feed_n = min(n_samples, int(_FLUSH_SILENCE_S * self._rate))
        chunks = self.feed(np.zeros(feed_n, dtype=np.float32))
        self._skipped_samples += n_samples - feed_n
        return chunks

    def flush(self) -> list[SpeechChunk]:
        """Конец записи: вернуть фразу, оборванную «Стопом»."""
        self._vad.flush()
        return self._drain()

    def _drain(self) -> list[SpeechChunk]:
        chunks: list[SpeechChunk] = []
        while not self._vad.empty():
            segment = self._vad.front
            samples = np.asarray(segment.samples, dtype=np.float32)
            chunks.append(SpeechChunk(self._track, (segment.start + self._skipped_samples) / self._rate, samples))
            self._vad.pop()
        return chunks
