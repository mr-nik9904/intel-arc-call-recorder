"""После «Стопа»: текст со спикерами в «Загрузках», запись цела при любой ошибке."""
from pathlib import Path

import numpy as np
import pytest

from call_recorder.finalize import finalize
from call_recorder.models import AsrSegment, SpeechChunk, Word
from call_recorder.pause import PauseLog
from call_recorder.segment_store import SegmentStore
from call_recorder.session import read_meta
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.voice_store import VoiceStore
from tests.conftest import load_fixture, silence
from tests.session_builder import make_session


def _words(start: float, text: str) -> tuple[Word, ...]:
    return tuple(Word(start + i * 0.5, start + i * 0.5 + 0.4, " " + w) for i, w in enumerate(text.split()))


def _store(path: Path, *segments: AsrSegment) -> None:
    store = SegmentStore(path)
    for segment in segments:
        store.append(segment)
    store.close()


def test_finalize_writes_txt_and_marks_done(tmp_path: Path, voice_model: Path) -> None:
    remote = load_fixture("ru_irina_a.wav")
    session = make_session(tmp_path / "rec", np.concatenate([silence(6), load_fixture("ru_irina_b.wav")]), remote)
    _store(session.segments_path,
           AsrSegment("sys", 0.0, 5.6, _words(0.2, "Добрый день, давайте обсудим план")),
           AsrSegment("mic", 6.0, 11.4, _words(6.1, "Хорошо, я подготовлю смету")))
    voices = VoiceStore(session.voices_path)
    for window in SpeakerEmbedder(voice_model).windows(SpeechChunk("sys", 0.0, remote)):
        voices.append(window)
    voices.close()
    out = tmp_path / "Downloads"
    out.mkdir()
    path = finalize(session, out, num_speakers=None, failed_chunks=0, echo_threshold=0.6)
    text = path.read_text(encoding="utf-8")
    assert path.name == "созвон_2026-11-20_14-05.txt"
    assert "[00:00:00] Собеседник 1: Добрый день, давайте обсудим план" in text
    assert "[00:00:06] Я: Хорошо, я подготовлю смету" in text
    assert "длительность 00:00:11" in text
    assert read_meta(session).state == "done"


def test_finalize_without_remote_speech(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", load_fixture("ru_irina_b.wav"), silence(5.4))
    _store(session.segments_path, AsrSegment("mic", 0.0, 5.4, _words(0.1, "Тест микрофона")))
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "Я: Тест микрофона" in text
    assert "Собеседник" not in text
    assert read_meta(session).warning is None


def test_long_silent_remote_adds_warning_note_and_meta(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", silence(31), silence(31))
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "ВНИМАНИЕ: дорожка собеседников пуста" in text
    meta = read_meta(session)
    assert meta.state == "done"
    assert meta.warning is not None and "ВНИМАНИЕ" in meta.warning


def test_empty_call_still_gives_file(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", silence(3), silence(3))
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "Речь не найдена." in text


def test_failed_chunks_are_noted(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", silence(3), silence(3))
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=2, echo_threshold=0.6).read_text("utf-8")
    assert "Не распознано фрагментов: 2" in text


def test_crashed_wav_duration_is_restored(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", silence(12), silence(12), crash=True)
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "длительность 00:00:12" in text


def test_failed_finalize_keeps_recording_and_marks_failed(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", silence(3), silence(3))
    session.segments_path.write_text('мусор\n{"track": "mic", "start": 0, "end": 1, "words": []}\n', "utf-8")
    out = tmp_path / "Downloads"
    out.mkdir()
    with pytest.raises(ValueError):
        finalize(session, out, num_speakers=None, failed_chunks=0, echo_threshold=0.6)
    meta = read_meta(session)
    assert meta.state == "failed"
    assert meta.error and "строка 1" in meta.error
    assert session.mic_wav.is_file() and session.sys_wav.is_file()
    assert list(out.iterdir()) == []


def test_fillers_and_repeats_are_normalized_in_final_text(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", load_fixture("ru_irina_b.wav"), silence(5.4))
    _store(session.segments_path, AsrSegment("mic", 0.0, 1.5, _words(0.1, "ну это это тест")))
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "Я: Это тест" in text
    assert "ну это это" not in text


def test_pause_is_marked_in_transcript(tmp_path: Path) -> None:
    session = make_session(tmp_path / "rec", load_fixture("ru_irina_b.wav"), silence(5.4))
    _store(session.segments_path, AsrSegment("mic", 0.0, 1.5, _words(0.1, "Тест микрофона")))
    pauses = PauseLog(session.pauses_path)
    pauses.start(1000.0)
    pauses.pause(1002.0)
    pauses.resume(1004.0)
    pauses.close()
    text = finalize(session, tmp_path, num_speakers=None, failed_chunks=0, echo_threshold=0.6).read_text("utf-8")
    assert "— пауза 00:00:02–00:00:04 —" in text
