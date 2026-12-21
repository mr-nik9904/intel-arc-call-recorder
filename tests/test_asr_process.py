"""SubprocessTranscriber: ошибка загрузки приходит из воркера, процесс не остаётся висеть."""
from __future__ import annotations

from pathlib import Path

import pytest

from call_recorder.asr_process import SubprocessTranscriber


def test_missing_model_reports_worker_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Нет модели"):
        SubprocessTranscriber(tmp_path / "nope", "CPU", "ru")
