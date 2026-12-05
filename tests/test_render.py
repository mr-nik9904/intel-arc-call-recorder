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


def test_english_render_and_formats(tmp_path: Path) -> None:
    import json

    lines = [Line(5.0, "Me", "Hello"), Line(12.0, "Speaker 1", "Hi there")]
    txt = render(lines, START, 60, [], pauses=[(7.0, 10.0)], ui_lang="en")
    assert txt.splitlines()[0] == "Call 2026-11-20 14:05, duration 00:01:00"
    assert "— pause 00:00:07–00:00:10 —" in txt
    assert output_path(tmp_path, START, ui_lang="en", fmt="md").name == "call_2026-11-20_14-05.md"

    md = render(lines, START, 60, [], ui_lang="en", fmt="md")
    assert md.startswith("# Call 2026-11-20 14:05")
    assert "**Me:** Hello" in md

    raw_json = render(lines, START, 60, ["Note"], pauses=[(7.0, 10.0)], ui_lang="en", fmt="json")
    data = json.loads(raw_json)
    assert data["duration_s"] == 60
    assert len(data["lines"]) == 2
    assert data["lines"][0]["speaker"] == "Me"

    srt = render(lines, START, 60, [], ui_lang="en", fmt="srt")
    assert "00:00:05,000 --> 00:00:12,000" in srt
    assert "Me: Hello" in srt
