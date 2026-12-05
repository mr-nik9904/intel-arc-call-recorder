"""Речь режется на фразы по паузам; каждая фраза короче окна Whisper."""
from pathlib import Path

import numpy as np

from call_recorder.models import SpeechChunk
from call_recorder.vad import Segmenter
from tests.conftest import dialog_two_voices, load_fixture, silence


def _run(segmenter: Segmenter, audio: np.ndarray, step: int = 1600) -> list[SpeechChunk]:
    chunks: list[SpeechChunk] = []
    for i in range(0, audio.size, step):
        chunks.extend(segmenter.feed(audio[i : i + step]))
    return chunks + segmenter.flush()


def test_silence_gives_no_chunks(vad_model: Path) -> None:
    assert _run(Segmenter("sys", vad_model), silence(10)) == []


def test_dialog_split_into_three_phrases(vad_model: Path) -> None:
    audio, starts = dialog_two_voices()
    chunks = _run(Segmenter("sys", vad_model), audio)
    assert len(chunks) == 3
    assert all(c.track == "sys" for c in chunks)
    for chunk, expected in zip(chunks, starts, strict=True):
        assert abs(chunk.start - expected) < 0.4


def test_long_monologue_is_cut_below_30s(vad_model: Path) -> None:
    a = load_fixture("ru_irina_a.wav")
    chunks = _run(Segmenter("mic", vad_model), np.concatenate([a] * 8))
    assert chunks
    assert all(c.samples.size / 16000 <= 20.5 for c in chunks)


def test_speech_cut_by_stop_is_returned_on_flush(vad_model: Path) -> None:
    a = load_fixture("ru_irina_a.wav")
    segmenter = Segmenter("mic", vad_model)
    fed = segmenter.feed(a[: 3 * 16000])
    assert fed == []
    tail = segmenter.flush()
    assert len(tail) == 1


def test_whole_file_at_once_same_as_streaming(vad_model: Path) -> None:
    audio = np.concatenate([silence(3), load_fixture("ru_irina_a.wav"), silence(1)])
    streamed = _run(Segmenter("mic", vad_model), audio)
    at_once = _run(Segmenter("mic", vad_model), audio, step=audio.size)
    assert [round(c.start, 2) for c in at_once] == [round(c.start, 2) for c in streamed]
    assert len(at_once) == 1


def test_chunk_time_counts_from_track_start(vad_model: Path) -> None:
    a = load_fixture("ru_irina_a.wav")
    chunks = _run(Segmenter("mic", vad_model), np.concatenate([silence(30), a]))
    assert len(chunks) == 1
    assert abs(chunks[0].start - 30.0) < 0.4


def test_short_phrase_after_digital_silence_of_loopback_is_kept(vad_model: Path) -> None:
    """Регрессия живого прогона: loopback отдаёт ровные нули, «Добрый день» (3.4–3.8 с) терялся."""
    chunks = _run(Segmenter("sys", vad_model), load_fixture("live_loopback_start.wav"))
    assert chunks
    assert chunks[0].start < 3.6


def test_skip_silence_is_fast_and_preserves_timestamps(vad_model: Path) -> None:
    """Многочасовая тишина (сон ноутбука) не гоняется через Silero и не сбивает таймкоды."""
    import time

    seg = Segmenter("sys", vad_model)
    started = time.perf_counter()
    skipped = seg.skip_silence(3600 * 16000)
    elapsed = time.perf_counter() - started
    assert skipped == []
    assert elapsed < 1.0
    after = _run(seg, np.concatenate([silence(1), load_fixture("ru_irina_a.wav"), silence(1)]))
    assert len(after) == 1
    assert abs(after[0].start - 3601.0) < 0.6
