"""Текст расшифровки и имя файла в «Загрузках»."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from call_recorder.assemble import Line
from call_recorder.merge import format_timestamp


def render(lines: list[Line], started_at: datetime, duration_s: float, notes: list[str],
           pauses: Sequence[tuple[float, float]] = ()) -> str:
    header = f"Созвон {started_at:%Y-%m-%d %H:%M}, длительность {format_timestamp(duration_s)}"
    entries = [(ln.start, f"[{format_timestamp(ln.start)}] {ln.speaker}: {ln.text}") for ln in lines]
    entries += [(start, f"— пауза {format_timestamp(start)}–{format_timestamp(end)} —") for start, end in pauses]
    body = [text for _, text in sorted(entries, key=lambda entry: entry[0])]
    if not lines:
        body.insert(0, "Речь не найдена.")
    return "\n".join([header, *notes, "", *body]) + "\n"


def output_path(output_dir: Path, started_at: datetime) -> Path:
    base = f"созвон_{started_at:%Y-%m-%d_%H-%M}"
    candidate = output_dir / f"{base}.txt"
    number = 2
    while candidate.exists():
        candidate = output_dir / f"{base}_{number}.txt"
        number += 1
    return candidate
