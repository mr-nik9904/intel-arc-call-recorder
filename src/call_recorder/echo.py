"""Удаление эха собеседника с дорожки микрофона и галлюцинаций Whisper с обеих дорожек."""
from __future__ import annotations

from call_recorder.models import AsrSegment
from call_recorder.text_cleanup import is_hallucination, similarity

# Запас по времени вокруг реплики микрофона: задержка динамики→микрофон и неточность таймкодов
_SLACK_S = 1.0


def _heard_text(mic: AsrSegment, remote: list[AsrSegment]) -> str:
    """Только слова собеседника, прозвучавшие во время реплики микрофона (± запас), — иначе короткое эхо
    против длинного сегмента собеседника никогда не наберёт порог сходства."""
    begin, end = mic.start - _SLACK_S, mic.end + _SLACK_S
    return "".join(w.text for seg in remote for w in seg.words if w.end > begin and w.start < end)


def _is_echo(mic: AsrSegment, remote: list[AsrSegment], threshold: float) -> bool:
    heard = _heard_text(mic, remote)
    return bool(heard.strip()) and similarity(mic.text, heard) >= threshold


def drop_echo(segments: list[AsrSegment], threshold: float = 0.6) -> list[AsrSegment]:
    clean = [seg for seg in segments if not is_hallucination(seg.text)]
    remote = sorted((seg for seg in clean if seg.track == "sys"), key=lambda s: s.start)
    return [seg for seg in clean if seg.track == "sys" or not _is_echo(seg, remote, threshold)]
