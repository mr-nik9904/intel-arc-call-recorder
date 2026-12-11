"""Дорожка: звук устройства → WAV на диске + фразы в распознавание, по часам созвона."""
import logging
from pathlib import Path

import numpy as np
import pytest

from call_recorder.audio_source import AudioFormat
from call_recorder.models import SpeechChunk
from call_recorder.timeline import TrackTimeline
from call_recorder.track_pipeline import TrackPipeline
from call_recorder.vad import Segmenter
from call_recorder.wav_writer import StreamingWavWriter, read_wav
from tests.conftest import load_fixture, silence
from tests.sources import ScriptedSource


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _pipeline(tmp_path: Path, vad_model: Path, sources: list[ScriptedSource], clock: Clock,
              chunks: list[SpeechChunk]) -> TrackPipeline:
    queue = list(sources)
    return TrackPipeline("sys", lambda: queue.pop(0), StreamingWavWriter(tmp_path / "sys.wav"),
                         Segmenter("sys", vad_model), chunks.append, TrackTimeline(clock), clock)


def _play(pipe: TrackPipeline, source: ScriptedSource, clock: Clock, audio: np.ndarray) -> None:
    """Проиграть звук кусками по 0.1 с в реальном темпе часов, с тиком каждые 0.5 с."""
    step = 1600
    for i in range(0, audio.size, step):
        clock.now += 0.1
        source.emit(audio[i : i + step])
        if (i // step) % 5 == 4:
            pipe.tick()


def test_speech_chunks_reach_asr_with_call_time(tmp_path: Path, vad_model: Path) -> None:
    clock, source, chunks = Clock(), ScriptedSource(), []
    pipe = _pipeline(tmp_path, vad_model, [source], clock, chunks)
    pipe.start(clock.now)
    _play(pipe, source, clock, np.concatenate([silence(4), load_fixture("ru_irina_a.wav"), silence(1)]))
    pipe.stop()
    assert len(chunks) == 1
    assert chunks[0].track == "sys"
    assert 4.0 <= chunks[0].start <= 4.5


def test_silent_remote_track_keeps_full_length(tmp_path: Path, vad_model: Path) -> None:
    clock, source, chunks = Clock(), ScriptedSource(), []
    pipe = _pipeline(tmp_path, vad_model, [source], clock, chunks)
    pipe.start(clock.now)
    _play(pipe, source, clock, silence(2))
    for _ in range(16):  # 8 с без единого колбэка: в системе ничего не играет
        clock.now += 0.5
        pipe.tick()
    _play(pipe, source, clock, silence(1))
    pipe.stop()
    samples, _ = read_wav(tmp_path / "sys.wav")
    assert abs(samples.size / 16000 - 11.0) < 0.6


def test_device_error_mid_call_keeps_recording(tmp_path: Path, vad_model: Path,
                                               caplog: pytest.LogCaptureFixture) -> None:
    clock, chunks = Clock(), []
    first, second = ScriptedSource(AudioFormat(48000, 2, "int16")), ScriptedSource(AudioFormat(44100, 2, "int16"))
    pipe = _pipeline(tmp_path, vad_model, [first, second], clock, chunks)
    pipe.start(clock.now)
    _play(pipe, first, clock, silence(3))
    with caplog.at_level(logging.WARNING):
        first.fail("устройство отключено")
        clock.now += 2.5
        pipe.tick()
    assert first.stopped
    assert "переоткрываю" in caplog.text
    _play(pipe, second, clock, silence(3))
    pipe.stop()
    samples, _ = read_wav(tmp_path / "sys.wav")
    assert abs(samples.size / 16000 - 8.5) < 0.6


def test_stop_flushes_unfinished_phrase(tmp_path: Path, vad_model: Path) -> None:
    clock, source, chunks = Clock(), ScriptedSource(), []
    pipe = _pipeline(tmp_path, vad_model, [source], clock, chunks)
    pipe.start(clock.now)
    _play(pipe, source, clock, load_fixture("ru_irina_a.wav")[: 3 * 16000])
    pipe.stop()
    assert len(chunks) == 1
    assert source.stopped


def test_unavailable_device_is_retried(tmp_path: Path, vad_model: Path) -> None:
    clock, chunks = Clock(), []
    source = ScriptedSource()
    attempts: list[int] = []

    def factory() -> ScriptedSource:
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("нет устройства")
        return source

    pipe = TrackPipeline("mic", factory, StreamingWavWriter(tmp_path / "mic.wav"), Segmenter("mic", vad_model),
                         chunks.append, TrackTimeline(clock), clock)
    pipe.start(clock.now)
    clock.now += 2.5
    pipe.tick()
    assert len(attempts) == 2
    _play(pipe, source, clock, silence(1))
    pipe.stop()
    assert abs(read_wav(tmp_path / "mic.wav")[0].size / 16000 - 3.5) < 0.6


def test_paused_audio_is_silent_on_disk_and_not_transcribed(tmp_path: Path, vad_model: Path) -> None:
    """Пауза: речь не попадает ни в распознавание, ни в mic.wav; длина дорожки не меняется."""
    clock, source, chunks = Clock(), ScriptedSource(), []
    muted_from, muted_to = clock.now + 1.0, clock.now + 8.0
    pipe = TrackPipeline("mic", lambda: source, StreamingWavWriter(tmp_path / "mic.wav"), Segmenter("mic", vad_model),
                         chunks.append, TrackTimeline(clock), clock,
                         muted=lambda at: muted_from <= at < muted_to)
    pipe.start(clock.now)
    _play(pipe, source, clock, np.concatenate([silence(1), load_fixture("ru_irina_a.wav")[: 6 * 16000], silence(1)]))
    pipe.stop()
    samples, _ = read_wav(tmp_path / "mic.wav")
    assert chunks == []
    assert abs(samples.size / 16000 - 8.0) < 0.6
    assert float(np.abs(samples).max()) < 0.01


def test_suspend_without_resume_recovers_on_next_tick(tmp_path: Path, vad_model: Path) -> None:
    """Если refresh_host упал после suspend(), дорожка сама переоткроется на тике."""
    clock, chunks = Clock(), []
    first, second = ScriptedSource(), ScriptedSource()
    pipe = _pipeline(tmp_path, vad_model, [first, second], clock, chunks)
    pipe.start(clock.now)
    pipe.suspend()
    assert first.stopped
    clock.now += 2.5
    pipe.tick()
    _play(pipe, second, clock, silence(1))
    pipe.stop()
    assert second.stopped


def test_long_sleep_gap_does_not_freeze_pipeline(tmp_path: Path, vad_model: Path) -> None:
    """После сна ноутбука (10 мин) тик не вешает поток и сохраняет таймкоды."""
    import time

    clock, source, chunks = Clock(), ScriptedSource(), []
    pipe = _pipeline(tmp_path, vad_model, [source], clock, chunks)
    pipe.start(clock.now)
    clock.now += 600.0
    started = time.perf_counter()
    pipe.tick()
    assert time.perf_counter() - started < 2.0
    _play(pipe, source, clock, np.concatenate([silence(1), load_fixture("ru_irina_a.wav"), silence(1)]))
    pipe.stop()
    assert len(chunks) == 1
    assert 599.5 <= chunks[0].start <= 602.0


def test_raw_signal_peak_and_last_signal_time(tmp_path: Path, vad_model: Path) -> None:
    """Пик и время последнего сигнала нужны защите от молчащей дорожки собеседников."""
    clock, source, chunks = Clock(), ScriptedSource(), []
    pipe = _pipeline(tmp_path, vad_model, [source], clock, chunks)
    pipe.start(clock.now)
    _play(pipe, source, clock, np.concatenate([silence(1), load_fixture("ru_irina_a.wav")[:16000]]))
    assert pipe.signal_peak > 0.01
    assert pipe.signal_rms > 0.005
    signal_at = pipe.last_signal_at
    assert signal_at > clock.now - 10.0
    _play(pipe, source, clock, silence(2))
    assert pipe.last_signal_at == signal_at
