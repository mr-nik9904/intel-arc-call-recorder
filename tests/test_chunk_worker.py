"""Фоновый воркер: куски обрабатываются по очереди, сбой на одном не останавливает остальные."""
import threading
from pathlib import Path

import numpy as np

from call_recorder.asr_handler import QuietCounter, make_asr_handler
from call_recorder.chunk_worker import ChunkWorker
from call_recorder.models import Samples, SpeechChunk, Word
from call_recorder.segment_store import SegmentStore, read_segments


def _chunk(start: float, marker: float = 0.0) -> SpeechChunk:
    """Слышимый кусок 0.1 с (синус -10 дБ); первый сэмпл — метка для тестового движка."""
    samples = (0.3 * np.sin(np.arange(1600) / 5)).astype(np.float32)
    samples[0] = marker
    return SpeechChunk("mic", start, samples)


class FixedWords:
    """Движок для теста: отдаёт заданные слова, на куске с маркером 0.9 падает."""

    def transcribe(self, samples: Samples) -> list[Word]:
        if samples.size and samples[0] == np.float32(0.9):
            raise RuntimeError("сбой GPU")
        if samples.size and samples[0] == np.float32(0.5):
            return []
        return [Word(0.5, 0.9, " Привет")]


def test_words_shifted_to_call_time(tmp_path: Path) -> None:
    store = SegmentStore(tmp_path / "s.jsonl")
    make_asr_handler(FixedWords(), store)(_chunk(125.0))
    store.close()
    [segment] = read_segments(tmp_path / "s.jsonl")
    assert segment.words == (Word(125.5, 125.9, " Привет"),)
    assert (segment.track, segment.start, segment.end) == ("mic", 125.0, 125.1)


def test_empty_result_is_not_stored(tmp_path: Path) -> None:
    store = SegmentStore(tmp_path / "s.jsonl")
    make_asr_handler(FixedWords(), store)(_chunk(1.0, marker=0.5))
    store.close()
    assert read_segments(tmp_path / "s.jsonl") == []


def test_engine_error_on_one_chunk_does_not_stop_worker(tmp_path: Path) -> None:
    store = SegmentStore(tmp_path / "s.jsonl")
    worker = ChunkWorker("asr", make_asr_handler(FixedWords(), store))
    worker.start()
    for chunk in (_chunk(1.0), _chunk(2.0, marker=0.9), _chunk(3.0)):
        worker.submit(chunk)
    assert worker.finish(timeout_s=10)
    store.close()
    assert [s.start for s in read_segments(tmp_path / "s.jsonl")] == [1.0, 3.0]
    assert worker.failed == 1


def test_finish_waits_for_queue(tmp_path: Path) -> None:
    gate = threading.Event()
    done: list[float] = []

    def slow(chunk: SpeechChunk) -> None:
        gate.wait(5)
        done.append(chunk.start)

    worker = ChunkWorker("slow", slow)
    worker.start()
    for i in range(5):
        worker.submit(_chunk(float(i)))
    assert worker.pending >= 4
    gate.set()
    assert worker.finish(timeout_s=10)
    assert done == [0.0, 1.0, 2.0, 3.0, 4.0]
    assert worker.pending == 0


def test_finish_reports_timeout(tmp_path: Path) -> None:
    gate = threading.Event()
    worker = ChunkWorker("stuck", lambda chunk: gate.wait(5) and None)
    worker.start()
    worker.submit(_chunk(0.0))
    assert worker.finish(timeout_s=0.2) is False
    gate.set()


def test_near_silent_chunk_is_not_sent_to_engine(tmp_path: Path) -> None:
    """Whisper на почти тишине сочиняет «Спасибо.» — такие куски не распознаются."""
    class AlwaysThanks:
        calls = 0

        def transcribe(self, samples: Samples) -> list[Word]:
            AlwaysThanks.calls += 1
            return [Word(0.1, 0.5, " Спасибо.")]

    store = SegmentStore(tmp_path / "s.jsonl")
    handler = make_asr_handler(AlwaysThanks(), store)
    rng = np.random.default_rng(1)
    handler(SpeechChunk("mic", 18.8, rng.normal(0, 0.0008, 30000).astype(np.float32)))  # как в живом прогоне
    handler(SpeechChunk("mic", 26.1, rng.normal(0, 0.0034, 38000).astype(np.float32)))  # фон комнаты + щелчки
    handler(_chunk(30.0))
    store.close()
    assert AlwaysThanks.calls == 1
    assert [s.start for s in read_segments(tmp_path / "s.jsonl")] == [30.0]


def test_gate_threshold_and_quiet_share_are_counted(tmp_path: Path) -> None:
    counter = QuietCounter()
    store = SegmentStore(tmp_path / "s.jsonl")
    handler = make_asr_handler(FixedWords(), store, min_rms=0.0001, counter=counter)
    quiet = SpeechChunk("mic", 1.0, np.random.default_rng(2).normal(0, 0.001, 16000).astype(np.float32))
    handler(quiet)  # при пороге 0.0001 этот кусок — уже речь
    store.close()
    assert len(read_segments(tmp_path / "s.jsonl")) == 1
    strict = QuietCounter()
    make_asr_handler(FixedWords(), SegmentStore(tmp_path / "t.jsonl"), counter=strict)(quiet)
    assert (strict.quiet("mic"), strict.total("mic")) == (1, 1)
    assert strict.all_quiet("mic") and not strict.all_quiet("sys")
