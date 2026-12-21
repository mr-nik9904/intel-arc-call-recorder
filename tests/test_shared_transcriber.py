"""Запись можно начать, пока модель грузится: распознавание дождётся её, по одному потоку."""
import threading
import time

import numpy as np
import pytest

from call_recorder.models import Samples, Word
from call_recorder.transcriber import SharedTranscriber


class Slow:
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def transcribe(self, samples: Samples) -> list[Word]:
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self._lock:
            self.active -= 1
        return [Word(0, 1, " ок")]


def test_waits_for_engine_to_load() -> None:
    shared = SharedTranscriber()
    result: list[list[Word]] = []
    worker = threading.Thread(target=lambda: result.append(shared.transcribe(np.zeros(10, np.float32))))
    worker.start()
    time.sleep(0.2)
    assert result == []
    shared.set_engine(Slow())
    worker.join(2)
    assert result == [[Word(0, 1, " ок")]]


def test_one_call_at_a_time() -> None:
    engine = Slow()
    shared = SharedTranscriber()
    shared.set_engine(engine)
    threads = [threading.Thread(target=shared.transcribe, args=(np.zeros(10, np.float32),)) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert engine.max_active == 1


def test_load_failure_is_reported_to_callers() -> None:
    shared = SharedTranscriber()
    shared.set_error("Intel GPU недоступна")
    with pytest.raises(RuntimeError, match="GPU"):
        shared.transcribe(np.zeros(10, np.float32))


def test_any_load_failure_unblocks_callers() -> None:
    """Модель упала с «неожиданной» ошибкой — распознавание сразу отказывает, а не висит 600 с."""
    from call_recorder.transcriber import load_engine

    def broken() -> Slow:
        raise ValueError("битый файл модели")

    shared = SharedTranscriber()
    assert load_engine(shared, broken) == "битый файл модели"
    started = time.perf_counter()
    with pytest.raises(RuntimeError, match="битый файл"):
        shared.transcribe(np.zeros(10, np.float32))
    assert time.perf_counter() - started < 1
    assert shared.error == "битый файл модели"


def test_successful_load_reports_no_error() -> None:
    from call_recorder.transcriber import load_engine

    shared = SharedTranscriber()
    assert load_engine(shared, Slow) is None
    assert shared.error is None


def test_retry_after_failed_load_clears_error() -> None:
    """После неудачной загрузки (GPU) успешный повтор (CPU) не должен оставлять старую ошибку."""
    from call_recorder.transcriber import load_engine

    def broken() -> Slow:
        raise RuntimeError("GPU driver missing")

    shared = SharedTranscriber()
    assert load_engine(shared, broken) == "GPU driver missing"
    assert load_engine(shared, Slow) is None
    assert shared.error is None


class Closeable(Slow):
    def __init__(self) -> None:
        super().__init__()
        self.closed = False

    def close(self) -> None:
        self.closed = True


def test_unload_closes_engine_and_rejects_late_callers() -> None:
    from call_recorder.transcriber import load_engine

    engine = Closeable()
    shared = SharedTranscriber()
    assert load_engine(shared, lambda: engine) is None
    assert shared.is_loaded
    shared.unload()
    assert engine.closed
    assert not shared.is_loaded
    with pytest.raises(RuntimeError, match="выгружено"):
        shared.transcribe(np.zeros(10, np.float32))


def test_unload_during_load_closes_stale_engine() -> None:
    from call_recorder.transcriber import load_engine

    gate = threading.Event()
    engine = Closeable()

    def slow_factory() -> Closeable:
        gate.wait(2)
        return engine

    shared = SharedTranscriber()
    loader = threading.Thread(target=lambda: load_engine(shared, slow_factory))
    loader.start()
    time.sleep(0.1)
    shared.unload()  # поколение сменилось, пока фабрика ещё грузила модель
    gate.set()
    loader.join(2)
    assert engine.closed
    assert not shared.is_loaded
