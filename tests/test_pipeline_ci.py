"""Интеграционные тесты CallSession и recovery без Whisper-модели (работают в CI)."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest

from call_recorder.call_session import CallSession
from call_recorder.config import Config, OutputFormat
from call_recorder.models import Samples, SpeechChunk, Word
from call_recorder.recovery import recover_sessions
from call_recorder.session import find_unfinished, read_meta
from call_recorder.speakers import VoiceWindow
from tests.conftest import load_fixture, silence
from tests.sources import ScriptedSource


class _StubTranscriber:
    def __init__(self, reply: str = " тест фраза") -> None:
        self._reply = reply
        self.calls = 0

    def transcribe(self, samples: Samples) -> list[Word]:
        self.calls += 1
        dur = samples.size / 16000
        return [Word(0.0, max(0.2, dur), self._reply)]


class _StubEmbedder:
    def windows(self, chunk: SpeechChunk) -> list[VoiceWindow]:
        end = chunk.start + chunk.samples.size / 16000
        vec = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        return [VoiceWindow(chunk.start, end, vec)]


def _cfg(tmp_path: Path, ui_language: str = "ru", output_format: OutputFormat = "txt") -> Config:
    return Config(
        hotkey="ctrl+alt+r",
        recordings_dir=tmp_path / "recs",
        output_dir=tmp_path / "out",
        speakers_dialog_timeout_s=1,
        asr_device="CPU",
        mic_device_hint="",
        echo_similarity=0.6,
        min_speech_rms=0.005,
        ui_language=ui_language,
        output_format=output_format,
    )


def _play(source: ScriptedSource, audio: np.ndarray) -> None:
    for i in range(0, audio.size, 1600):
        source.emit(audio[i : i + 1600])
        time.sleep(0.02)


def test_call_session_full_cycle_without_gpu(tmp_path: Path, vad_model: Path) -> None:
    sources = {"mic": ScriptedSource(), "sys": ScriptedSource()}
    asr = _StubTranscriber(" hello world")
    call = CallSession(_cfg(tmp_path, ui_language="en", output_format="md"),
                       lambda track: sources[track], asr, _StubEmbedder(), vad_model)
    call.start()
    _play(sources["sys"], np.concatenate([load_fixture("ru_irina_a.wav")[: 2 * 16000], silence(1)]))
    _play(sources["mic"], np.concatenate([load_fixture("ru_irina_b.wav")[: 2 * 16000], silence(1)]))
    call.stop()
    out = call.finish(num_speakers=1)
    assert out.suffix == ".md"
    text = out.read_text(encoding="utf-8")
    assert "Speaker 1" in text or "Me" in text
    assert read_meta(call.session).state == "done"


def test_call_session_failed_start_marks_session_failed_and_cleans_up(tmp_path: Path, vad_model: Path) -> None:
    """Если старт падает на создании дорожки, сессия помечается failed и не висит в find_unfinished."""
    cfg = _cfg(tmp_path)
    missing_vad = tmp_path / "no-such-vad.onnx"
    call = CallSession(cfg, lambda _: ScriptedSource(), _StubTranscriber(), _StubEmbedder(), missing_vad)
    with pytest.raises(FileNotFoundError):
        call.start()
    assert find_unfinished(cfg.recordings_dir) == []
    folders = list(cfg.recordings_dir.iterdir())
    assert len(folders) == 1
    assert read_meta(call_session_from_dir(folders[0])).state == "failed"


def call_session_from_dir(root: Path):
    from call_recorder.session import Session

    return Session(root)


def test_park_and_streaming_recovery_respects_split_rms(tmp_path: Path, vad_model: Path) -> None:
    """Тихий собеседник (rms ~0.003) сохраняется при восстановлении с раздельными порогами mic/sys."""
    cfg = _cfg(tmp_path)
    sources = {"mic": ScriptedSource(), "sys": ScriptedSource()}
    # Паркуем созвон без распознавания (пустой transcriber не вызываем)
    from call_recorder.transcriber import SharedTranscriber

    broken = SharedTranscriber()
    broken.set_error("offline")
    call = CallSession(cfg, lambda track: sources[track], broken, _StubEmbedder(), vad_model)
    call.start()
    # Подаём на sys речь с пониженной громкостью (~0.003 RMS — ниже 0.005 mic, но выше 0.002 sys)
    raw = load_fixture("ru_irina_a.wav")[: 3 * 16000]
    current_rms = float(np.sqrt(np.mean(np.square(raw))))
    quiet_sys = (raw * (0.0035 / max(current_rms, 1e-6))).astype(np.float32)
    _play(sources["sys"], np.concatenate([quiet_sys, silence(1)]))
    call.stop()
    call.park()

    unfinished = find_unfinished(cfg.recordings_dir)
    assert unfinished == [call.session]
    asr = _StubTranscriber(" тихий собеседник")
    ready = recover_sessions(
        unfinished, cfg.output_dir, asr, _StubEmbedder(), vad_model, cfg.echo_similarity,
        min_rms={"mic": cfg.effective_rms("mic"), "sys": cfg.effective_rms("sys")},
    )
    assert len(ready) == 1
    assert "тихий собеседник" in ready[0].read_text(encoding="utf-8")
