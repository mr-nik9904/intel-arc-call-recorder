"""Тестовый источник звука: проигрывает реальное аудио (фикстуры) в колбэк по команде теста."""
from collections.abc import Callable

import numpy as np

from call_recorder.audio_source import AudioFormat

MONO_16K = AudioFormat(16000, 1, "int16")


class ScriptedSource:
    def __init__(self, fmt: AudioFormat = MONO_16K) -> None:
        self._fmt = fmt
        self.on_data: Callable[[bytes], None] | None = None
        self.on_error: Callable[[str], None] | None = None
        self.stopped = False

    @property
    def format(self) -> AudioFormat:
        return self._fmt

    def start(self, on_data: Callable[[bytes], None], on_error: Callable[[str], None]) -> None:
        self.on_data, self.on_error = on_data, on_error

    def stop(self) -> None:
        self.stopped = True

    def emit(self, audio_16k: np.ndarray) -> None:
        """Отдать звук (16 кГц моно float) в формате источника одним куском."""
        if self.on_data is None:
            raise RuntimeError("источник не запущен")
        n = int(audio_16k.size * self._fmt.rate / 16000)
        resampled = np.interp(np.linspace(0, audio_16k.size - 1, n), np.arange(audio_16k.size), audio_16k)
        frames = np.repeat(resampled[:, None], self._fmt.channels, axis=1)
        self.on_data((frames * 32767).astype("<i2").tobytes())

    def fail(self, message: str) -> None:
        if self.on_error is None:
            raise RuntimeError("источник не запущен")
        self.on_error(message)
