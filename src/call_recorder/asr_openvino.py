"""Whisper large-v3-turbo (int8, OpenVINO IR) на встроенной видеокарте Intel через OpenVINO GenAI."""
from __future__ import annotations

import logging
import time
from pathlib import Path

import openvino
import openvino_genai

from call_recorder.models import Samples, Word

log = logging.getLogger("asr")


class OpenVinoWhisper:
    def __init__(self, model_dir: Path, device: str = "GPU", language: str = "ru") -> None:
        if not model_dir.is_dir():
            raise FileNotFoundError(f"Нет модели распознавания: {model_dir}")
        available = openvino.Core().available_devices
        if device not in available:
            raise RuntimeError(f"Устройство {device} недоступно для распознавания, есть: {available}")
        started = time.perf_counter()
        # word_timestamps нужно уже при создании: пайплайн перестраивает слои внимания
        self._pipe = openvino_genai.ASRPipeline(str(model_dir), device, word_timestamps=True)
        self._language: str | None = None if language == "auto" else f"<|{language}|>"
        log.info("модель %s загружена на %s (язык=%s) за %.1f с", model_dir.name, device, language,
                 time.perf_counter() - started)

    def transcribe(self, samples: Samples) -> list[Word]:
        if samples.size == 0:
            return []
        if self._language is None:
            result = self._pipe.generate(samples, task="transcribe", word_timestamps=True)
        else:
            result = self._pipe.generate(samples, language=self._language, task="transcribe", word_timestamps=True)
        if not result.words:
            return []
        return [Word(float(w.start_ts), float(w.end_ts), str(w.text)) for w in result.words[0]]
