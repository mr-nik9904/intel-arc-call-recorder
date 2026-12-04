"""Рекордер в реальном времени: обе дорожки одной длины, даже если собеседники молчат."""
import threading
import time
from pathlib import Path

import numpy as np

from call_recorder.models import SpeechChunk
from call_recorder.pause import PauseLog, read_pauses
from call_recorder.recorder import Recorder
from call_recorder.timeline import TrackTimeline
from call_recorder.track_pipeline import TrackPipeline
from call_recorder.vad import Segmenter
from call_recorder.wav_writer import StreamingWavWriter, read_wav
from tests.sources import ScriptedSource


def _pipe(tmp_path: Path, vad_model: Path, track: str, source: ScriptedSource,
          chunks: list[SpeechChunk]) -> TrackPipeline:
    return TrackPipeline(track, lambda: source, StreamingWavWriter(tmp_path / f"{track}.wav"),
                         Segmenter(track, vad_model), chunks.append, TrackTimeline(time.monotonic),
                         time.monotonic)


def test_both_tracks_have_equal_length_when_remote_is_silent(tmp_path: Path, vad_model: Path) -> None:
    mic, sys, chunks = ScriptedSource(), ScriptedSource(), []
    recorder = Recorder(_pipe(tmp_path, vad_model, "mic", mic, chunks),
                        _pipe(tmp_path, vad_model, "sys", sys, chunks), time.monotonic, tick_s=0.1)
    recorder.start()
    assert recorder.is_recording
    stop = threading.Event()

    def speak() -> None:  # микрофон шлёт звук каждые 0.1 с, loopback молчит
        while not stop.wait(0.1):
            mic.emit(np.zeros(1600, dtype=np.float32))

    talker = threading.Thread(target=speak)
    talker.start()
    time.sleep(3.0)
    stop.set()
    talker.join()
    duration = recorder.stop()
    assert not recorder.is_recording
    mic_len = read_wav(tmp_path / "mic.wav")[0].size / 16000
    sys_len = read_wav(tmp_path / "sys.wav")[0].size / 16000
    assert abs(duration - 3.0) < 0.5
    assert abs(mic_len - sys_len) < 0.6
    assert sys_len > 2.4


def test_pause_and_resume_are_journaled(tmp_path: Path, vad_model: Path) -> None:
    mic, sys, chunks = ScriptedSource(), ScriptedSource(), []
    pauses = PauseLog(tmp_path / "pauses.jsonl")
    recorder = Recorder(_pipe(tmp_path, vad_model, "mic", mic, chunks),
                        _pipe(tmp_path, vad_model, "sys", sys, chunks), time.monotonic, tick_s=0.1, pauses=pauses)
    recorder.start()
    time.sleep(0.3)
    assert recorder.toggle_pause() is True
    assert recorder.paused
    time.sleep(0.5)
    assert recorder.toggle_pause() is False
    assert not recorder.paused
    recorder.stop()
    [(start, end)] = read_pauses(tmp_path / "pauses.jsonl", duration_s=10.0)
    assert 0.2 < start < 0.6
    assert 0.4 < end - start < 0.8
