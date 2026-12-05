"""Голоса собеседников различаются по эмбеддингам, посчитанным по ходу созвона."""
from pathlib import Path

import numpy as np

from call_recorder.clustering import cluster_turns
from call_recorder.models import SpeechChunk
from call_recorder.speakers import SpeakerEmbedder, VoiceWindow
from tests.conftest import load_fixture, silence


def _window(start: float, vector: list[float]) -> VoiceWindow:
    v = np.array(vector, dtype=np.float32)
    return VoiceWindow(start, start + 4.0, v / np.linalg.norm(v))


def _speaker_of(turns: list, t: float) -> int:
    return next(turn.speaker for turn in turns if turn.start <= t < turn.end)


def test_windows_cover_chunk_in_call_time(voice_model: Path) -> None:
    embedder = SpeakerEmbedder(voice_model)
    chunk = SpeechChunk("sys", 100.0, np.concatenate([load_fixture("ru_irina_a.wav")] * 2))  # ~11.4 с
    windows = embedder.windows(chunk)
    assert [round(w.start, 1) for w in windows] == [100.0, 102.0, 104.0, 106.0, 108.0]
    assert abs(windows[-1].end - (100.0 + chunk.samples.size / 16000)) < 0.01
    assert all(abs(float(np.linalg.norm(w.embedding)) - 1.0) < 1e-3 for w in windows)


def test_short_chunk_gives_no_windows(voice_model: Path) -> None:
    assert SpeakerEmbedder(voice_model).windows(SpeechChunk("sys", 0.0, silence(0.8))) == []


def test_two_tts_voices_separated(voice_model: Path) -> None:
    embedder = SpeakerEmbedder(voice_model)
    windows = []
    for start, name in ((0.0, "ru_irina_a.wav"), (10.0, "zira_c.wav"), (20.0, "ru_irina_b.wav")):
        windows += embedder.windows(SpeechChunk("sys", start, load_fixture(name)))
    # Две синтетические женские дикторши похожи сильнее, чем живые люди: число задаёт окно «сколько собеседников»
    turns = cluster_turns(windows, num_speakers=2)
    irina_a, zira, irina_b = _speaker_of(turns, 1.0), _speaker_of(turns, 11.0), _speaker_of(turns, 21.0)
    assert irina_a == irina_b
    assert zira != irina_a


def test_one_speaker_answer_skips_clustering() -> None:
    windows = [_window(0, [1, 0]), _window(4, [0, 1])]
    assert {t.speaker for t in cluster_turns(windows, num_speakers=1)} == {0}


def test_known_number_of_speakers_is_used() -> None:
    windows = [_window(i * 4, [1, 0.05 * i]) for i in range(5)] + [_window(20 + i * 4, [0, 1]) for i in range(5)]
    turns = cluster_turns(windows, num_speakers=2)
    assert len({t.speaker for t in turns}) == 2
    assert _speaker_of(turns, 1) != _speaker_of(turns, 21)


def test_more_speakers_than_windows_is_clamped() -> None:
    windows = [_window(0, [1, 0]), _window(4, [0, 1])]
    assert len({t.speaker for t in cluster_turns(windows, num_speakers=6)}) == 2


def test_tiny_cluster_absorbed() -> None:
    windows = [_window(i * 4, [1, 0.01 * i, 0]) for i in range(30)] + [_window(200, [0, 0, 1])]
    assert {t.speaker for t in cluster_turns(windows, num_speakers=None)} == {0}


def test_no_windows_no_turns() -> None:
    assert cluster_turns([], num_speakers=None) == []


def test_short_guest_speaker_in_long_call_is_preserved() -> None:
    """Гость, говоривший 20 с (10 окон) на длинном созвоне (300 окон, 3.2% < 5%), не поглощается."""
    main = [_window(i * 2.0, [1.0, 0.001 * (i % 5), 0.0]) for i in range(300)]
    guest = [_window(600.0 + i * 2.0, [0.0, 0.0, 1.0]) for i in range(10)]
    turns = cluster_turns(main + guest, num_speakers=None)
    assert len({t.speaker for t in turns}) == 2
