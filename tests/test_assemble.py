"""Итоговая расшифровка: «Я» с микрофона, собеседники по голосу, всё по времени."""
from call_recorder.assemble import Line, assemble
from call_recorder.models import AsrSegment, SpeakerTurn, Track, Word


def _seg(track: Track, start: float, end: float, text: str) -> AsrSegment:
    words = text.split()
    step = (end - start) / len(words)
    return AsrSegment(track, start, end,
                      tuple(Word(start + i * step, start + (i + 1) * step, " " + w) for i, w in enumerate(words)))


def test_mic_is_me_and_remote_voices_numbered_by_appearance() -> None:
    segments = [_seg("sys", 0, 3, "Добрый день коллеги"), _seg("mic", 3.5, 5, "Привет"),
                _seg("sys", 6, 8, "Я тоже здесь")]
    turns = [SpeakerTurn(0, 3.2, 7), SpeakerTurn(5.8, 8, 2)]
    lines = assemble(segments, turns)
    assert [ln.speaker for ln in lines] == ["Собеседник 1", "Я", "Собеседник 2"]
    assert lines[0] == Line(0.0, "Собеседник 1", "Добрый день коллеги")


def test_remote_segment_split_where_speaker_changes() -> None:
    segments = [_seg("sys", 0, 8, "раз два три четыре пять шесть семь восемь")]
    turns = [SpeakerTurn(0, 4, 0), SpeakerTurn(4, 8, 1)]
    lines = assemble(segments, turns)
    assert [(ln.speaker, ln.text) for ln in lines] == [
        ("Собеседник 1", "раз два три четыре"), ("Собеседник 2", "пять шесть семь восемь")]


def test_remote_without_voice_data_is_one_person() -> None:
    lines = assemble([_seg("sys", 0, 2, "алло"), _seg("sys", 10, 12, "слышно")], [])
    assert {ln.speaker for ln in lines} == {"Собеседник 1"}


def test_only_me_talking_gives_only_me() -> None:
    lines = assemble([_seg("mic", 0, 2, "тест микрофона")], [])
    assert lines == [Line(0.0, "Я", "тест микрофона")]


def test_consecutive_lines_same_speaker_merged() -> None:
    lines = assemble([_seg("mic", 0, 2, "первая фраза"), _seg("mic", 2.5, 4, "вторая фраза")], [])
    assert lines == [Line(0.0, "Я", "первая фраза вторая фраза")]


def test_long_pause_keeps_separate_lines() -> None:
    lines = assemble([_seg("mic", 0, 2, "первая"), _seg("mic", 10, 12, "вторая")], [])
    assert len(lines) == 2


def test_long_monologue_split_into_paragraphs() -> None:
    """Минута речи без пауз длиннее 2 с — не один абзац: новая строка не реже чем раз в ~30 с."""
    spans = [(4.6, 6.6), (7.5, 13.7), (14.5, 24.2), (24.8, 45.1), (45.3, 61.4), (62.5, 66.1)]
    lines = assemble([_seg("mic", s, e, f"фраза номер {i}") for i, (s, e) in enumerate(spans)], [])
    assert [ln.start for ln in lines] == [4.6, 24.8, 45.3]
    assert all(ln.speaker == "Я" for ln in lines)
    assert " ".join(ln.text for ln in lines).count("фраза") == len(spans)


def test_remote_and_me_interleave_in_time_order() -> None:
    lines = assemble([_seg("sys", 0, 2, "алло"), _seg("mic", 5, 7, "да слышу"), _seg("sys", 10, 12, "отлично")], [])
    assert [(ln.start, ln.speaker, ln.text) for ln in lines] == [
        (0.0, "Собеседник 1", "алло"), (5.0, "Я", "да слышу"), (10.0, "Собеседник 1", "отлично")]


def test_echo_removed_before_assembly() -> None:
    segments = [_seg("sys", 0, 4, "давайте обсудим план работ"), _seg("mic", 0.2, 4.1, "давайте обсудим план работ")]
    assert [ln.speaker for ln in assemble(segments, [SpeakerTurn(0, 4, 0)])] == ["Собеседник 1"]


def test_nothing_recognized_gives_no_lines() -> None:
    assert assemble([], []) == []


def test_english_speaker_labels() -> None:
    segments = [_seg("sys", 0, 3, "Hello there"), _seg("mic", 4, 6, "Hi")]
    lines = assemble(segments, [SpeakerTurn(0, 3, 0)], ui_lang="en")
    assert [(ln.speaker, ln.text) for ln in lines] == [("Speaker 1", "Hello there"), ("Me", "Hi")]
