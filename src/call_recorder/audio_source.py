"""Интерфейс источника звука (микрофон или loopback) и формат его данных."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

SampleFormat = Literal["int16", "float32"]


@dataclass(frozen=True)
class AudioFormat:
    rate: int
    channels: int
    sample_format: SampleFormat


class AudioSource(Protocol):
    @property
    def format(self) -> AudioFormat: ...

    def start(self, on_data: Callable[[bytes], None], on_error: Callable[[str], None]) -> None: ...

    def stop(self) -> None: ...
