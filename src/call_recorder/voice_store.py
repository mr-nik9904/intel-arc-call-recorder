"""Хранилище эмбеддингов голоса собеседников (jsonl), пишется по ходу созвона."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import numpy as np

from call_recorder.jsonl import JsonlAppender, read_jsonl
from call_recorder.models import SpeechChunk
from call_recorder.speakers import VoiceWindow, WindowSource


class VoiceStore:
    def __init__(self, path: Path) -> None:
        self._out = JsonlAppender(path)

    def append(self, window: VoiceWindow) -> None:
        self._out.append({
            "start": window.start,
            "end": window.end,
            "embedding": [round(float(x), 6) for x in window.embedding],
        })

    def close(self) -> None:
        self._out.close()


def read_windows(path: Path) -> list[VoiceWindow]:
    windows: list[VoiceWindow] = []
    for number, row in enumerate(read_jsonl(path), start=1):
        try:
            vector = np.asarray(cast(list[float], row["embedding"]), dtype=np.float32)
            windows.append(VoiceWindow(float(cast(float, row["start"])), float(cast(float, row["end"])), vector))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}: повреждена строка {number}: {exc}") from exc
    return windows


def make_voice_handler(embedder: WindowSource, store: VoiceStore) -> Callable[[SpeechChunk], None]:
    def handle(chunk: SpeechChunk) -> None:
        for window in embedder.windows(chunk):
            store.append(window)

    return handle
