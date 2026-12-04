"""Пауза записи: звук на паузе не пишется, интервалы помнятся на диске для отметок в тексте."""
from pathlib import Path

from call_recorder.pause import PauseLog, read_pauses


def _log(tmp_path: Path) -> PauseLog:
    log = PauseLog(tmp_path / "pauses.jsonl")
    log.start(100.0)
    return log


def test_audio_inside_pause_is_muted(tmp_path: Path) -> None:
    log = _log(tmp_path)
    assert log.pause(105.0)
    assert log.paused
    assert log.resume(110.0)
    assert not log.paused
    assert [log.covers(t) for t in (104.9, 105.0, 107.0, 110.0, 110.1)] == [False, True, True, False, False]


def test_pauses_are_kept_on_disk_in_call_time(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.pause(105.0)
    log.resume(110.0)
    log.pause(130.0)
    log.resume(131.5)
    log.close()
    assert read_pauses(tmp_path / "pauses.jsonl", duration_s=60.0) == [(5.0, 10.0), (30.0, 31.5)]


def test_stop_while_paused_ends_pause_at_call_end(tmp_path: Path) -> None:
    log = _log(tmp_path)
    log.pause(120.0)
    log.close()
    assert read_pauses(tmp_path / "pauses.jsonl", duration_s=45.0) == [(20.0, 45.0)]


def test_repeated_pause_or_resume_is_ignored(tmp_path: Path) -> None:
    log = _log(tmp_path)
    assert not log.resume(101.0)
    assert log.pause(102.0)
    assert not log.pause(103.0)
    log.resume(104.0)
    log.close()
    assert read_pauses(tmp_path / "pauses.jsonl", duration_s=10.0) == [(2.0, 4.0)]


def test_call_without_pauses_leaves_no_file(tmp_path: Path) -> None:
    _log(tmp_path).close()
    assert not (tmp_path / "pauses.jsonl").exists()
    assert read_pauses(tmp_path / "pauses.jsonl", duration_s=10.0) == []
