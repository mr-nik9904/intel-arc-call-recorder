"""Общие типы данных: слова, отрезки спикеров, куски речи и распознанные сегменты."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt

Track = Literal["mic", "sys"]
Samples = npt.NDArray[np.float32]


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: int


@dataclass(frozen=True)
class SpeechChunk:
    """Кусок речи одной дорожки; start — секунды от начала созвона."""

    track: Track
    start: float
    samples: Samples


@dataclass(frozen=True)
class AsrSegment:
    """Распознанный кусок речи с пословными таймкодами (время созвона)."""

    track: Track
    start: float
    end: float
    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return "".join(w.text for w in self.words).strip()
