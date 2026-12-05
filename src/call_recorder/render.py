"""Текст расшифровки (txt / md / json / srt) и имя файла в «Загрузках»."""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from call_recorder.assemble import Line
from call_recorder.config import OutputFormat
from call_recorder.i18n import strings
from call_recorder.merge import format_timestamp


def _srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    sec, rem_ms = divmod(ms, 1000)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{rem_ms:03d}"


def _render_txt(lines: list[Line], header: str, notes: list[str], pauses: Sequence[tuple[float, float]],
                pause_fmt: str, no_speech: str) -> str:
    entries = [(ln.start, f"[{format_timestamp(ln.start)}] {ln.speaker}: {ln.text}") for ln in lines]
    entries += [
        (start, pause_fmt.format(start=format_timestamp(start), end=format_timestamp(end)))
        for start, end in pauses
    ]
    body = [text for _, text in sorted(entries, key=lambda entry: entry[0])]
    if not lines:
        body.insert(0, no_speech)
    return "\n".join([header, *notes, "", *body]) + "\n"


def _render_md(lines: list[Line], header: str, notes: list[str], pauses: Sequence[tuple[float, float]],
               pause_fmt: str, no_speech: str) -> str:
    entries = [(ln.start, f"- `[{format_timestamp(ln.start)}]` **{ln.speaker}:** {ln.text}") for ln in lines]
    entries += [
        (start, f"\n> {pause_fmt.format(start=format_timestamp(start), end=format_timestamp(end))}\n")
        for start, end in pauses
    ]
    body = [text for _, text in sorted(entries, key=lambda entry: entry[0])]
    if not lines:
        body.insert(0, f"*{no_speech}*")
    note_lines = [f"> {n}" for n in notes]
    return "\n".join([f"# {header}", *note_lines, "", *body]) + "\n"


def _render_json(lines: list[Line], started_at: datetime, duration_s: float, notes: list[str],
                 pauses: Sequence[tuple[float, float]]) -> str:
    payload = {
        "started_at": started_at.isoformat(),
        "duration_s": round(duration_s, 3),
        "notes": list(notes),
        "pauses": [{"start": round(s, 3), "end": round(e, 3)} for s, e in pauses],
        "lines": [{"start": round(ln.start, 3), "speaker": ln.speaker, "text": ln.text} for ln in lines],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _render_srt(lines: list[Line], duration_s: float) -> str:
    blocks: list[str] = []
    for idx, ln in enumerate(lines, start=1):
        nxt_start = lines[idx].start if idx < len(lines) else max(duration_s, ln.start + 3.0)
        end = max(ln.start + 1.0, min(nxt_start, ln.start + 30.0))
        blocks.append(f"{idx}\n{_srt_time(ln.start)} --> {_srt_time(end)}\n{ln.speaker}: {ln.text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def render(lines: list[Line], started_at: datetime, duration_s: float, notes: list[str],
           pauses: Sequence[tuple[float, float]] = (), ui_lang: str = "ru", fmt: OutputFormat = "txt") -> str:
    tr = strings(ui_lang)
    header = tr.call_header_fmt.format(date=f"{started_at:%Y-%m-%d %H:%M}", duration=format_timestamp(duration_s))
    if fmt == "md":
        return _render_md(lines, header, notes, pauses, tr.pause_fmt, tr.no_speech)
    if fmt == "json":
        return _render_json(lines, started_at, duration_s, notes, pauses)
    if fmt == "srt":
        return _render_srt(lines, duration_s)
    return _render_txt(lines, header, notes, pauses, tr.pause_fmt, tr.no_speech)


def output_path(output_dir: Path, started_at: datetime, ui_lang: str = "ru", fmt: OutputFormat = "txt") -> Path:
    prefix = strings(ui_lang).file_prefix
    base = f"{prefix}_{started_at:%Y-%m-%d_%H-%M}"
    candidate = output_dir / f"{base}.{fmt}"
    number = 2
    while candidate.exists():
        candidate = output_dir / f"{base}_{number}.{fmt}"
        number += 1
    return candidate
