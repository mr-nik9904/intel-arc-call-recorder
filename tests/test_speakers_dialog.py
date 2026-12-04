"""Окно «Сколько было собеседников?»: без ответа закрывается само (запуск: pytest -m hardware)."""
import time

import pytest

from call_recorder.speakers_dialog import SpeakersDialog


@pytest.mark.hardware
def test_no_answer_means_auto_after_timeout() -> None:
    dialog = SpeakersDialog()
    dialog.start()
    started = time.perf_counter()
    assert dialog.ask(timeout_s=1) is None
    assert time.perf_counter() - started < 3
    assert dialog.ask(timeout_s=1) is None  # окно можно показать снова
    dialog.stop()
