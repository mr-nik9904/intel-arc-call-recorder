"""Текст живого окна: разбор segments.jsonl без падения на недописанной последней строке."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from call_recorder.i18n import Strings
from call_recorder.merge import format_timestamp
from call_recorder.text_normalize import normalize_text

log = logging.getLogger("live")
MAX_LINES = 200


def speaker_label(track: str, tr: Strings) -> str:
    return tr.me if track == "mic" else tr.speaker_fmt.format(n="").strip()


def read_live_lines(path: Path, tr: Strings, limit: int = MAX_LINES) -> list[str]:
    """Последние распознанные фразы; не падает на недописанной последней строке."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        log.warning("не удалось прочитать живые сегменты %s: %s", path, exc)
        return []
    lines: list[str] = []
    for raw in text.splitlines()[-limit:]:
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        track, start, words = data.get("track"), data.get("start"), data.get("words")
        if track not in ("mic", "sys") or not isinstance(start, int | float) or not isinstance(words, list):
            continue
        content = normalize_text("".join(str(word[2]) for word in words
                                         if isinstance(word, list) and len(word) >= 3))
        if content:
            lines.append(f"[{format_timestamp(float(start))}] {speaker_label(str(track), tr)}: {content}")
    return lines
