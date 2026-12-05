"""Сборка расшифровки из двух дорожек: «Я» с микрофона, «Собеседник N» по голосу."""
from __future__ import annotations

from dataclasses import dataclass

from call_recorder.echo import drop_echo
from call_recorder.i18n import strings
from call_recorder.merge import build_utterances, continues, renumber_by_first_appearance, smooth
from call_recorder.models import AsrSegment, SpeakerTurn
from call_recorder.text_cleanup import clean_text

ME = "Я"


@dataclass(frozen=True)
class Line:
    start: float
    speaker: str
    text: str


@dataclass(frozen=True)
class _Span:
    start: float
    end: float
    speaker: str
    text: str


def assemble(segments: list[AsrSegment], turns: list[SpeakerTurn], echo_threshold: float = 0.6,
             ui_lang: str = "ru") -> list[Line]:
    tr = strings(ui_lang)
    clean = drop_echo(segments, echo_threshold)
    spans = [
        _Span(s.start, s.end, tr.me, txt)
        for s in clean
        if s.track == "mic" and (txt := clean_text(s.text))
    ]
    spans += _remote_spans([s for s in clean if s.track == "sys"], turns, tr.speaker_fmt)
    spans.sort(key=lambda span: span.start)
    return _merge(spans)


def _remote_spans(segments: list[AsrSegment], turns: list[SpeakerTurn], speaker_fmt: str) -> list[_Span]:
    words = [w for seg in sorted(segments, key=lambda s: s.start) for w in seg.words]
    utterances = smooth(build_utterances(words, turns))
    numbers = renumber_by_first_appearance(utterances)
    return [
        _Span(u.start, u.end, speaker_fmt.format(n=numbers[u.speaker]), txt)
        for u in utterances
        if (txt := clean_text(u.text))
    ]


def _merge(spans: list[_Span]) -> list[Line]:
    """Соседние реплики одного человека с паузой меньше 2 с — одна строка, но не длиннее 30 с."""
    merged: list[_Span] = []
    for span in spans:
        last = merged[-1] if merged else None
        if last and last.speaker == span.speaker and continues(last.start, last.end, span.start, span.end):
            merged[-1] = _Span(last.start, max(last.end, span.end), last.speaker, f"{last.text} {span.text}")
            continue
        merged.append(span)
    return [Line(s.start, s.speaker, s.text) for s in merged]
