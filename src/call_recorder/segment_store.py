"""Хранилище распознанных сегментов (jsonl): каждая строка сразу на диске."""
from __future__ import annotations

from pathlib import Path
from typing import cast

from call_recorder.jsonl import JsonDict, JsonlAppender, read_jsonl
from call_recorder.models import AsrSegment, Word


class SegmentStore:
    def __init__(self, path: Path) -> None:
        self._out = JsonlAppender(path)

    def append(self, segment: AsrSegment) -> None:
        self._out.append({
            "track": segment.track,
            "start": segment.start,
            "end": segment.end,
            "words": [[w.start, w.end, w.text] for w in segment.words],
        })

    def close(self) -> None:
        self._out.close()


def read_segments(path: Path) -> list[AsrSegment]:
    segments: list[AsrSegment] = []
    for number, row in enumerate(read_jsonl(path), start=1):
        try:
            segments.append(_parse(row))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}: повреждена строка {number}: {exc}") from exc
    return segments


def _parse(row: JsonDict) -> AsrSegment:
    track = row["track"]
    if track not in ("mic", "sys"):
        raise ValueError(f"неизвестная дорожка {track!r}")
    raw_words = cast(list[list[object]], row["words"])
    words = tuple(Word(float(cast(float, s)), float(cast(float, e)), str(t)) for s, e, t in raw_words)
    return AsrSegment(track, float(cast(float, row["start"])), float(cast(float, row["end"])), words)
