"""Сессия созвона на диске: папка, состояние, поиск незавершённых после падения."""
from datetime import datetime
from pathlib import Path

from call_recorder.session import create_session, find_unfinished, read_meta, write_state

START = datetime(2026, 11, 20, 14, 5, 9)


def test_new_session_folder_named_by_start_time(tmp_path: Path) -> None:
    session = create_session(tmp_path, START)
    assert session.root.name == "2026-11-20_14-05-09"
    assert read_meta(session).state == "recording"
    assert read_meta(session).started_at == START


def test_second_session_same_second_gets_suffix(tmp_path: Path) -> None:
    create_session(tmp_path, START)
    assert create_session(tmp_path, START).root.name == "2026-11-20_14-05-09_2"


def test_state_roundtrip_and_unfinished_listing(tmp_path: Path) -> None:
    done = create_session(tmp_path, START)
    write_state(done, "done")
    crashed = create_session(tmp_path, datetime(2026, 11, 20, 15, 0, 0))
    assert find_unfinished(tmp_path) == [crashed]
    write_state(crashed, "failed", error="нет модели", warning="нет собеседников")
    meta = read_meta(crashed)
    assert (meta.state, meta.error, meta.warning) == ("failed", "нет модели", "нет собеседников")


def test_finalizing_session_counts_as_unfinished(tmp_path: Path) -> None:
    session = create_session(tmp_path, START)
    write_state(session, "finalizing")
    assert find_unfinished(tmp_path) == [session]


def test_folder_with_corrupt_meta_is_skipped_not_crash(tmp_path: Path) -> None:
    broken = tmp_path / "2026-11-20_10-00-00"
    broken.mkdir()
    (broken / "meta.json").write_text("{не json", encoding="utf-8")
    (tmp_path / "просто папка").mkdir()
    good = create_session(tmp_path, START)
    assert find_unfinished(tmp_path) == [good]


def test_missing_recordings_dir_means_nothing_unfinished(tmp_path: Path) -> None:
    assert find_unfinished(tmp_path / "нет") == []


def test_prune_old_sessions_removes_only_expired_done(tmp_path: Path) -> None:
    from call_recorder.session import prune_old_sessions

    old_done = create_session(tmp_path, datetime(2026, 10, 1, 10, 0, 0))
    write_state(old_done, "done")
    old_failed = create_session(tmp_path, datetime(2026, 10, 2, 10, 0, 0))
    write_state(old_failed, "failed", error="err")
    fresh_done = create_session(tmp_path, datetime(2026, 11, 18, 10, 0, 0))
    write_state(fresh_done, "done")

    removed = prune_old_sessions(tmp_path, keep_days=30, now=datetime(2026, 11, 20, 12, 0, 0))
    assert removed == 1
    assert not old_done.root.exists()
    assert old_failed.root.exists()
    assert fresh_done.root.exists()
