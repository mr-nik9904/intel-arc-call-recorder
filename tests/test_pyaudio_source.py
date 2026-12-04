"""Реальные устройства ноутбука: микрофон и loopback открываются и дают звук (запуск: pytest -m hardware)."""
import time

import pytest

from call_recorder.pyaudio_source import PortAudioHost, PyAudioSource


@pytest.mark.hardware
@pytest.mark.parametrize("kind", ["mic", "loopback"])
def test_default_device_opens_and_delivers_data(kind: str) -> None:
    received: list[bytes] = []
    errors: list[str] = []
    host = PortAudioHost()
    source = PyAudioSource(host, kind)
    source.start(received.append, errors.append)
    time.sleep(2.0)
    source.stop()
    host.close()
    assert errors == []
    assert source.format.rate in (16000, 44100, 48000, 96000)
    if kind == "mic":
        assert sum(len(b) for b in received) > 0


@pytest.mark.hardware
@pytest.mark.parametrize("kind", ["mic", "loopback"])
def test_device_opens_from_fresh_thread(kind: str) -> None:
    """Запись стартует из потока горячей клавиши, где COM никто не инициализировал."""
    import threading

    host = PortAudioHost()
    failures: list[str] = []

    def open_and_close() -> None:
        try:
            source = PyAudioSource(host, kind)
            source.start(lambda data: None, failures.append)
            time.sleep(0.5)
            source.stop()
        except OSError as exc:
            failures.append(str(exc))

    worker = threading.Thread(target=open_and_close)
    worker.start()
    worker.join()
    host.close()
    assert failures == []
