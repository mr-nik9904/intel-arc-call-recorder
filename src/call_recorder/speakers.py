"""Эмбеддинги голоса (WeSpeaker ResNet34) по окнам кусков дорожки собеседников."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from call_recorder.models import Samples, SpeechChunk

WINDOW_S = 4.0
HOP_S = 2.0
MIN_WINDOW_S = 1.0
_RATE = 16000


@dataclass(frozen=True)
class VoiceWindow:
    start: float
    end: float
    embedding: Samples  # L2-норма 1


class WindowSource(Protocol):
    def windows(self, chunk: SpeechChunk) -> list[VoiceWindow]: ...


def _spans(length_s: float) -> list[tuple[float, float]]:
    """Окна 4 с с шагом 2 с; хвост ≥ 1 с — отдельным окном до конца куска."""
    spans: list[tuple[float, float]] = []
    start = 0.0
    while start + WINDOW_S <= length_s + 1e-9:
        spans.append((start, start + WINDOW_S))
        start += HOP_S
    if length_s - start >= MIN_WINDOW_S and (not spans or spans[-1][1] < length_s):
        spans.append((start, length_s))
    return spans


class SpeakerEmbedder:
    def __init__(self, model_path: Path, num_threads: int = 2) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"Нет модели голоса: {model_path}")
        import sherpa_onnx

        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model_path), num_threads=num_threads)
        if not config.validate():
            raise ValueError(f"Некорректная конфигурация эмбеддингов: {config}")
        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
        self._lock = threading.Lock()

    def windows(self, chunk: SpeechChunk) -> list[VoiceWindow]:
        length_s = chunk.samples.size / _RATE
        result: list[VoiceWindow] = []
        for begin, end in _spans(length_s):
            piece = chunk.samples[round(begin * _RATE):round(end * _RATE)]
            result.append(VoiceWindow(chunk.start + begin, chunk.start + end, self._embed(piece)))
        return result

    def _embed(self, samples: Samples) -> Samples:
        with self._lock:
            stream = self._extractor.create_stream()
            stream.accept_waveform(_RATE, samples)
            stream.input_finished()
            vector = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm == 0.0:
            raise ValueError("нулевой эмбеддинг голоса")
        return (vector / norm).astype(np.float32)
