"""Эмбеддинги голоса сохраняются по ходу созвона и переживают падение."""
from pathlib import Path

import numpy as np

from call_recorder.models import SpeechChunk
from call_recorder.speakers import VoiceWindow
from call_recorder.voice_store import VoiceStore, make_voice_handler, read_windows


def _w(start: float) -> VoiceWindow:
    v = np.arange(1, 257, dtype=np.float32)
    return VoiceWindow(start, start + 4, v / np.linalg.norm(v))


def test_voice_windows_survive_reopen_and_truncation(tmp_path: Path) -> None:
    path = tmp_path / "v.jsonl"
    store = VoiceStore(path)
    store.append(_w(0.0))
    store.append(_w(2.0))
    store.close()
    with path.open("a", encoding="utf-8") as f:
        f.write('{"start": 4.0, "end": 8.0, "embedding": [0.1, 0.')
    windows = read_windows(path)
    assert [w.start for w in windows] == [0.0, 2.0]
    assert np.allclose(windows[0].embedding, _w(0.0).embedding, atol=1e-5)


def test_handler_stores_windows_of_chunk(tmp_path: Path) -> None:
    class TwoWindows:
        def windows(self, chunk: SpeechChunk) -> list[VoiceWindow]:
            return [_w(chunk.start), _w(chunk.start + 2)]

    store = VoiceStore(tmp_path / "v.jsonl")
    make_voice_handler(TwoWindows(), store)(SpeechChunk("sys", 10.0, np.zeros(16000, dtype=np.float32)))
    store.close()
    assert [w.start for w in read_windows(tmp_path / "v.jsonl")] == [10.0, 12.0]
