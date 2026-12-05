"""Распознанные сегменты пишутся построчно и переживают падение программы."""
from pathlib import Path

import pytest

from call_recorder.models import AsrSegment, Word
from call_recorder.segment_store import SegmentStore, read_segments

SEG_A = AsrSegment("mic", 1.0, 2.5, (Word(1.0, 1.6, " Привет"), Word(1.6, 2.5, " всем.")))
SEG_B = AsrSegment("sys", 3.0, 4.0, (Word(3.0, 4.0, " Здорово."),))


def test_segments_survive_reopen(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    store = SegmentStore(path)
    store.append(SEG_A)
    store.append(SEG_B)
    store.close()
    assert read_segments(path) == [SEG_A, SEG_B]
    assert read_segments(path)[0].text == "Привет всем."


def test_segments_visible_before_close(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    store = SegmentStore(path)
    store.append(SEG_A)
    assert read_segments(path) == [SEG_A]
    store.close()


def test_reopen_appends_not_overwrites(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    first = SegmentStore(path)
    first.append(SEG_A)
    first.close()
    second = SegmentStore(path)
    second.append(SEG_B)
    second.close()
    assert read_segments(path) == [SEG_A, SEG_B]


def test_truncated_last_line_after_crash_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    store = SegmentStore(path)
    store.append(SEG_A)
    store.close()
    with path.open("a", encoding="utf-8") as f:
        f.write('{"track": "mic", "sta')
    assert read_segments(path) == [SEG_A]


def test_corrupt_line_in_middle_raises(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    path.write_text('мусор\n{"track": "mic", "start": 0, "end": 1, "words": []}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="строка 1"):
        read_segments(path)


def test_missing_store_means_no_segments(tmp_path: Path) -> None:
    assert read_segments(tmp_path / "нет.jsonl") == []


def test_append_after_torn_line_keeps_file_readable(tmp_path: Path) -> None:
    path = tmp_path / "segments.jsonl"
    path.write_text('{"track": "mic", "start": 0, "end": 1, "words": []}\n{"track": "mic", "sta', encoding="utf-8")
    store = SegmentStore(path)
    store.append(SEG_B)
    store.close()
    assert read_segments(path)[-1] == SEG_B
    assert len(read_segments(path)) == 2


def test_append_after_close_does_not_crash(tmp_path: Path) -> None:
    """Если воркер проснулся после таймаута и закрытия стора, он не падает на закрытом файле."""
    path = tmp_path / "segments.jsonl"
    store = SegmentStore(path)
    store.append(SEG_A)
    store.close()
    store.append(SEG_B)
    assert read_segments(path) == [SEG_A]
