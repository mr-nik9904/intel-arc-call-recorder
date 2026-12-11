"""Разбор живого текста: подписи, таймкоды и безопасность недописанной строки."""
from __future__ import annotations

import json
from pathlib import Path

from call_recorder.i18n import strings
from call_recorder.live_text import read_live_lines


def _row(track: str, start: float, text: str) -> str:
    return json.dumps({"track": track, "start": start, "end": start + 1.0,
                       "words": [[start, start + 0.4, " " + text]]}, ensure_ascii=False)


def test_reads_live_lines_with_me_and_remote_labels(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    path.write_text("\n".join([_row("mic", 1.0, "Привет"), _row("sys", 2.0, "Слышу")]) + "\n",
                    encoding="utf-8")
    lines = read_live_lines(path, strings("ru"))
    assert lines == ["[00:00:01] Я: Привет", "[00:00:02] Собеседник: Слышу"]


def test_torn_last_line_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    path.write_text(_row("mic", 3.0, "Готово") + "\n" + '{"track": "sys", "start": 4.2, "words"',
                    encoding="utf-8")
    assert read_live_lines(path, strings("ru")) == ["[00:00:03] Я: Готово"]


def test_missing_file_gives_empty_text(tmp_path: Path) -> None:
    assert read_live_lines(tmp_path / "nope.jsonl", strings("ru")) == []
