"""Потоковая запись WAV (16 бит моно): заголовок обновляется по ходу, файл читаем после падения."""
from __future__ import annotations

import logging
import struct
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from call_recorder.models import Samples

log = logging.getLogger("wav")
HEADER_SIZE = 44
BYTES_PER_SAMPLE = 2
_MAX_DATA_BYTES = 0xFFFFFFFF - 36
_SILENCE_CHUNK_SAMPLES = 32000
_SILENCE_CHUNK_BYTES = b"\x00" * (_SILENCE_CHUNK_SAMPLES * BYTES_PER_SAMPLE)


def _header(sample_rate: int, data_size: int) -> bytes:
    capped = min(data_size, _MAX_DATA_BYTES)
    byte_rate = sample_rate * BYTES_PER_SAMPLE
    return (
        b"RIFF" + struct.pack("<I", 36 + capped) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, byte_rate, BYTES_PER_SAMPLE, 16)
        + b"data" + struct.pack("<I", capped)
    )


class StreamingWavWriter:
    def __init__(self, path: Path, sample_rate: int = 16000, header_interval_s: float = 5.0) -> None:
        self._rate = sample_rate
        self._interval = int(header_interval_s * sample_rate)
        self._samples = 0
        self._since_header = 0
        self._file = path.open("wb")
        self._file.write(_header(sample_rate, 0))
        self._file.flush()

    @property
    def duration_s(self) -> float:
        return self._samples / self._rate

    def write(self, samples: Samples) -> None:
        if samples.size == 0:
            return
        pcm = np.clip(np.round(samples * 32768.0), -32768, 32767).astype("<i2")
        self._file.write(pcm.tobytes())
        # Сброс в ОС на каждой записи: при падении процесса теряется не больше одного куска
        self._file.flush()
        self._samples += pcm.size
        self._since_header += pcm.size
        if self._since_header >= self._interval:
            self._update_header()

    def write_silence(self, n_samples: int) -> None:
        """Записать `n_samples` нулей чанками без выделения больших массивов (защита от сна)."""
        if n_samples <= 0:
            return
        remaining = n_samples
        while remaining >= _SILENCE_CHUNK_SAMPLES:
            self._file.write(_SILENCE_CHUNK_BYTES)
            remaining -= _SILENCE_CHUNK_SAMPLES
        if remaining > 0:
            self._file.write(b"\x00" * (remaining * BYTES_PER_SAMPLE))
        self._file.flush()
        self._samples += n_samples
        self._since_header += n_samples
        if self._since_header >= self._interval:
            self._update_header()

    def close(self) -> None:
        if self._file.closed:
            return
        self._update_header()
        self._file.close()

    def _update_header(self) -> None:
        # Сначала сами данные, потом размеры — заголовок не обгоняет то, что реально на диске
        self._file.flush()
        position = self._file.tell()
        self._file.seek(0)
        self._file.write(_header(self._rate, self._samples * BYTES_PER_SAMPLE))
        self._file.seek(position)
        self._file.flush()
        self._since_header = 0


def repair_wav(path: Path) -> float:
    """Пересчитать размеры в заголовке по длине файла; вернуть длительность в секундах."""
    with path.open("r+b") as f:
        head = f.read(HEADER_SIZE)
        if len(head) < HEADER_SIZE or head[:4] != b"RIFF" or head[36:40] != b"data":
            raise ValueError(f"{path}: не похоже на WAV этой программы")
        rate = int.from_bytes(head[24:28], "little")
        f.seek(0, 2)
        data_size = f.tell() - HEADER_SIZE
        data_size -= data_size % BYTES_PER_SAMPLE
        f.truncate(HEADER_SIZE + data_size)
        f.seek(0)
        f.write(_header(rate, data_size))
    duration = data_size / BYTES_PER_SAMPLE / rate
    log.info("%s: заголовок восстановлен, %.1f с", path.name, duration)
    return duration


def read_wav(path: Path) -> tuple[Samples, int]:
    with wave.open(str(path)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != BYTES_PER_SAMPLE:
            raise ValueError(f"{path}: нужен WAV 16 бит моно")
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return (raw.astype(np.float32) / 32768.0), w.getframerate()


def iter_wav_chunks(path: Path, start_sample: int = 0,
                    chunk_samples: int = 16000 * 30) -> Iterator[tuple[Samples, int]]:
    """Стриминговое чтение WAV чанками без загрузки многочасового файла целиком в память."""
    with wave.open(str(path)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != BYTES_PER_SAMPLE:
            raise ValueError(f"{path}: нужен WAV 16 бит моно")
        rate = w.getframerate()
        total = w.getnframes()
        pos = max(0, min(start_sample, total))
        if pos:
            w.setpos(pos)
        while pos < total:
            to_read = min(chunk_samples, total - pos)
            raw = np.frombuffer(w.readframes(to_read), dtype="<i2")
            if raw.size == 0:
                break
            pos += raw.size
            yield (raw.astype(np.float32) / 32768.0), rate


def wav_rms(path: Path) -> float:
    """RMS всей дорожки потоково: отличает пустую запись от тихой речи без загрузки в память."""
    total = 0
    sumsq = 0.0
    for samples, _ in iter_wav_chunks(path):
        sumsq += float(np.dot(samples, samples))
        total += samples.size
    if total == 0:
        return 0.0
    return float((sumsq / total) ** 0.5)
