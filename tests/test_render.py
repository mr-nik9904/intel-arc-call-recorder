"""Текстовый файл расшифровки и его имя в «Загрузках»."""
from datetime import datetime
from pathlib import Path

from call_recorder.assemble import Line
from call_recorder.render import output_path, render

START = datetime(2026, 11, 20, 14, 5, 30)


def test_render_format() -> None:
    text = render([Line(3855.4, "Я", "Привет"), Line(3860.0, "Собеседник 1", "Здравствуйте")], START, 4000, [])
    lines = text.splitlines()
    assert lines[0] == "Созвон 2026-11-20 14:05, длительность 01:06:40"
    assert lines[1] == ""
    assert lines[2:] == ["[01:04:15] Я: Привет", "[01:04:20] Собеседник 1: Здравствуйте"]


def test_notes_go_under_header() -> None:
    text = render([Line(0, "Я", "раз")], START, 10, ["Не распознано фрагментов: 2"])
    assert text.splitlines()[:3] == ["Созвон 2026-11-20 14:05, длительность 00:00:10",
                                     "Не распознано фрагментов: 2", ""]


def test_empty_call_renders_note() -> None:
    assert "Речь не найдена." in render([], START, 3, [])


def test_pause_marked_between_lines_in_time_order() -> None:
    lines = [Line(300.0, "Я", "до паузы"), Line(470.0, "Собеседник 1", "после паузы")]
    body = render(lines, START, 600, [], pauses=[(312.0, 460.0)]).splitlines()[2:]
    assert body == ["[00:05:00] Я: до паузы", "— пауза 00:05:12–00:07:40 —", "[00:07:50] Собеседник 1: после паузы"]


def test_output_name_collision_gets_suffix(tmp_path: Path) -> None:
    first = output_path(tmp_path, START)
    assert first.name == "созвон_2026-11-20_14-05.txt"
    first.write_text("x", encoding="utf-8")
    assert output_path(tmp_path, START).name == "созвон_2026-11-20_14-05_2.txt"
