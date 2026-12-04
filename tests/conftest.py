"""Общие тестовые данные: сгенерированные голоса Windows и модели из рантайм-папки."""
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from call_recorder.paths import models_dir

if TYPE_CHECKING:
    from call_recorder.asr_openvino import OpenVinoWhisper

FIXTURES = Path(__file__).parent / "fixtures"
RATE = 16000


def load_fixture(name: str) -> np.ndarray:
    with wave.open(str(FIXTURES / name)) as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return raw.astype(np.float32) / 32768.0


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE), dtype=np.float32)


def dialog_two_voices() -> tuple[np.ndarray, list[float]]:
    """a (Irina) + 2 с тишины + c (Zira) + 2 с тишины + b (Irina); вернуть звук и начала фраз."""
    a, c, b = load_fixture("ru_irina_a.wav"), load_fixture("zira_c.wav"), load_fixture("ru_irina_b.wav")
    starts = [0.0, (a.size + 2 * RATE) / RATE, (a.size + c.size + 4 * RATE) / RATE]
    return np.concatenate([a, silence(2), c, silence(2), b]), starts


def _model(name: str) -> Path:
    path = models_dir() / name
    if not path.exists():
        pytest.skip(f"нет модели {path} — запустите scripts/install.ps1")
    return path


@pytest.fixture
def vad_model() -> Path:
    return _model("silero_vad.onnx")


@pytest.fixture
def voice_model() -> Path:
    return _model("wespeaker_resnet34.onnx")


@pytest.fixture(scope="session")
def asr_model() -> Path:
    return _model("whisper-large-v3-turbo-int8-ov")


@pytest.fixture(scope="session")
def engine(asr_model: Path) -> Iterator["OpenVinoWhisper"]:
    """Модель грузится ~20 с — один раз на весь прогон тестов."""
    from call_recorder.asr_openvino import OpenVinoWhisper

    yield OpenVinoWhisper(asr_model, device="GPU", language="ru")
