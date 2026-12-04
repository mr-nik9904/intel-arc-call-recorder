"""Созвон целиком без железа: голоса из фикстур в обе дорожки → txt со спикерами в «Загрузках»."""
import time
from pathlib import Path

import numpy as np

from call_recorder.asr_openvino import OpenVinoWhisper
from call_recorder.call_session import CallSession
from call_recorder.config import Config
from call_recorder.session import read_meta
from call_recorder.speakers import SpeakerEmbedder
from tests.conftest import load_fixture, silence
from tests.sources import ScriptedSource


def _config(tmp_path: Path) -> Config:
    return Config(hotkey="ctrl+alt+r", recordings_dir=tmp_path / "Созвоны", output_dir=tmp_path / "Downloads",
                  speakers_dialog_timeout_s=1, asr_device="GPU", mic_device_hint="", echo_similarity=0.6,
                  min_speech_rms=0.005)


def _play_realtime(source: ScriptedSource, audio: np.ndarray) -> None:
    for i in range(0, audio.size, 1600):
        source.emit(audio[i : i + 1600])
        time.sleep(0.1)


def test_call_produces_transcript_with_me_and_remote(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                                     voice_model: Path) -> None:
    sources = {"mic": ScriptedSource(), "sys": ScriptedSource()}
    call = CallSession(_config(tmp_path), lambda track: sources[track], engine, SpeakerEmbedder(voice_model),
                       vad_model)
    call.start()
    _play_realtime(sources["sys"], np.concatenate([load_fixture("ru_irina_a.wav"), silence(1)]))
    _play_realtime(sources["mic"], np.concatenate([load_fixture("ru_irina_b.wav"), silence(1)]))
    duration = call.stop()
    started = time.perf_counter()
    path = call.finish(num_speakers=None)
    assert time.perf_counter() - started < 30
    text = path.read_text(encoding="utf-8").lower()
    assert path.parent == tmp_path / "Downloads"
    assert "собеседник 1: добрый день" in text
    assert "я: хорошо" in text
    assert text.index("собеседник 1") < text.index("я: хорошо")
    assert duration > 12
    assert read_meta(call.session).state == "done"


def test_call_without_engine_is_parked_and_recovered_later(tmp_path: Path, engine: OpenVinoWhisper,
                                                         vad_model: Path, voice_model: Path) -> None:
    """Модель не загрузилась: созвон не помечается готовым с пустым текстом, а ждёт следующего запуска."""
    from call_recorder.recovery import recover_sessions
    from call_recorder.session import find_unfinished
    from call_recorder.transcriber import SharedTranscriber

    broken = SharedTranscriber()
    broken.set_error("Intel GPU недоступна")
    sources = {"mic": ScriptedSource(), "sys": ScriptedSource()}
    cfg = _config(tmp_path)
    call = CallSession(cfg, lambda track: sources[track], broken, SpeakerEmbedder(voice_model), vad_model)
    call.start()
    _play_realtime(sources["mic"], np.concatenate([load_fixture("ru_irina_a.wav"), silence(1)]))
    call.stop()
    call.park()
    assert find_unfinished(cfg.recordings_dir) == [call.session]
    paths = recover_sessions(find_unfinished(cfg.recordings_dir), cfg.output_dir, engine,
                             SpeakerEmbedder(voice_model), vad_model, 0.6)
    assert "я: добрый день" in paths[0].read_text(encoding="utf-8").lower()


def test_all_too_quiet_mic_is_reported_in_transcript(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                                     voice_model: Path) -> None:
    """Если микрофон слишком тихий, реплики «Я» не пропадают молча — в тексте подсказка."""
    sources = {"mic": ScriptedSource(), "sys": ScriptedSource()}
    call = CallSession(_config(tmp_path), lambda track: sources[track], engine, SpeakerEmbedder(voice_model),
                       vad_model)
    call.start()
    _play_realtime(sources["mic"], np.concatenate([load_fixture("ru_irina_a.wav") * 0.01, silence(1)]))
    call.stop()
    text = call.finish(num_speakers=None).read_text(encoding="utf-8")
    assert "уровень микрофона" in text
    assert "min_speech_rms" in text
