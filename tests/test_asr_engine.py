"""Whisper на Intel GPU распознаёт русскую речь с пословными таймкодами (нужна модель и GPU)."""
import time
from pathlib import Path

import pytest

from call_recorder.asr_openvino import OpenVinoWhisper
from tests.conftest import load_fixture, silence


def test_russian_phrase_recognized(engine: OpenVinoWhisper) -> None:
    started = time.perf_counter()
    words = engine.transcribe(load_fixture("ru_irina_a.wav"))
    elapsed = time.perf_counter() - started
    text = "".join(w.text for w in words).lower()
    assert "план" in text
    assert "недел" in text
    assert elapsed < 3.0


def test_word_timestamps_inside_chunk(engine: OpenVinoWhisper) -> None:
    audio = load_fixture("ru_irina_b.wav")
    words = engine.transcribe(audio)
    duration = audio.size / 16000
    assert words
    for word in words:
        assert 0.0 <= word.start <= word.end <= duration + 0.3
    assert [w.start for w in words] == sorted(w.start for w in words)


def test_silence_does_not_crash(engine: OpenVinoWhisper) -> None:
    assert isinstance(engine.transcribe(silence(5)), list)


def test_missing_gpu_device_is_reported(asr_model: Path) -> None:
    with pytest.raises(RuntimeError, match="недоступно"):
        OpenVinoWhisper(asr_model, device="GPU.7", language="ru")
