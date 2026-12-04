"""Программа упала посреди созвона — при следующем запуске расшифровка дособирается сама."""
from pathlib import Path

import numpy as np

from call_recorder.asr_openvino import OpenVinoWhisper
from call_recorder.models import AsrSegment, Word
from call_recorder.recovery import recover_sessions, recover_tail, recover_unfinished
from call_recorder.segment_store import SegmentStore, read_segments
from call_recorder.session import find_unfinished, read_meta
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.voice_store import read_windows
from tests.conftest import load_fixture, silence
from tests.session_builder import make_session


def test_crashed_session_is_completed_on_next_start(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                                    voice_model: Path) -> None:
    session = make_session(tmp_path / "rec", np.concatenate([load_fixture("ru_irina_a.wav"), silence(1)]),
                           np.concatenate([silence(7), load_fixture("ru_irina_b.wav"), silence(1)]), crash=True)
    out = tmp_path / "Downloads"
    out.mkdir()
    paths = recover_unfinished(tmp_path / "rec", out, engine, SpeakerEmbedder(voice_model), vad_model, 0.6)
    assert len(paths) == 1
    text = paths[0].read_text(encoding="utf-8").lower()
    assert "я: добрый день" in text
    assert "собеседник 1: хорошо" in text
    assert read_meta(session).state == "done"
    assert read_windows(session.voices_path)


def test_recovery_transcribes_only_missing_tail(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                               voice_model: Path) -> None:
    a, b = load_fixture("ru_irina_a.wav"), load_fixture("ru_irina_b.wav")
    session = make_session(tmp_path / "rec", np.concatenate([a, silence(2), b, silence(1)]), silence(15), crash=True)
    store = SegmentStore(session.segments_path)
    store.append(AsrSegment("mic", 0.0, a.size / 16000, (Word(0.1, 1.0, " Уже распознано"),)))
    store.close()
    added = recover_tail(session, engine, SpeakerEmbedder(voice_model), vad_model)
    segments = read_segments(session.segments_path)
    assert added == 1
    assert len(segments) == 2
    assert segments[1].start >= a.size / 16000 + 1.5
    assert "смет" in segments[1].text.lower()


def test_only_sessions_snapshotted_at_startup_are_recovered(tmp_path: Path, engine: OpenVinoWhisper,
                                                            vad_model: Path, voice_model: Path) -> None:
    crashed = make_session(tmp_path / "rec", silence(2), silence(2), crash=True)
    snapshot = find_unfinished(tmp_path / "rec")
    live = make_session(tmp_path / "rec", silence(2), silence(2), crash=True)  # созвон, начатый после запуска
    recover_sessions(snapshot, tmp_path, engine, SpeakerEmbedder(voice_model), vad_model, 0.6)
    assert read_meta(crashed).state == "done"
    assert read_meta(live).state == "recording"


def test_one_broken_session_does_not_block_others(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                                  voice_model: Path) -> None:
    broken = make_session(tmp_path / "rec", silence(2), silence(2), crash=True)
    broken.segments_path.write_text('мусор\n{"track": "mic", "start": 0, "end": 1, "words": []}\n', "utf-8")
    good = make_session(tmp_path / "rec", silence(2), silence(2), crash=True)
    paths = recover_unfinished(tmp_path / "rec", tmp_path, engine, SpeakerEmbedder(voice_model), vad_model, 0.6)
    assert len(paths) == 1
    assert read_meta(broken).state == "failed"
    assert read_meta(good).state == "done"


def test_power_loss_with_torn_jsonl_lines_still_recovers(tmp_path: Path, engine: OpenVinoWhisper, vad_model: Path,
                                                         voice_model: Path) -> None:
    """Отключение питания: последняя строка обоих jsonl оборвана — дописывание не должно её «вклеить»."""
    a = load_fixture("ru_irina_a.wav")
    session = make_session(tmp_path / "rec", np.concatenate([a, silence(1)]),
                           np.concatenate([silence(7), load_fixture("ru_irina_b.wav"), silence(1)]), crash=True)
    session.segments_path.write_text('{"track": "mic", "sta', encoding="utf-8")
    session.voices_path.write_text('{"start": 0.0, "end": 4.0, "embedding": [0.1, 0.', encoding="utf-8")
    paths = recover_unfinished(tmp_path / "rec", tmp_path, engine, SpeakerEmbedder(voice_model), vad_model, 0.6)
    assert len(paths) == 1
    assert read_meta(session).state == "done"
    assert "собеседник 1: хорошо" in paths[0].read_text(encoding="utf-8").lower()
