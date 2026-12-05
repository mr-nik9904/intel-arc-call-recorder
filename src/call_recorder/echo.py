"""Удаление эха собеседника с дорожки микрофона и галлюцинаций Whisper с обеих дорожек."""
from __future__ import annotations

from bisect import bisect_left

from call_recorder.models import AsrSegment
from call_recorder.text_cleanup import is_hallucination, similarity

# Запас по времени вокруг реплики микрофона: задержка динамики→микрофон и неточность таймкодов
_SLACK_S = 1.0


def _heard_text(mic: AsrSegment, remote: list[AsrSegment], remote_starts: list[float], max_len: float) -> str:
    """Только слова собеседника, прозвучавшие во время реплики микрофона (± запас), — иначе короткое эхо
    против длинного сегмента собеседника никогда не наберёт порог сходства."""
    begin, end = mic.start - _SLACK_S, mic.end + _SLACK_S
    lo = bisect_left(remote_starts, begin - max_len)
    hi = bisect_left(remote_starts, end)
    return "".join(
        w.text
        for seg in remote[max(0, lo - 1) : hi]
        if seg.end > begin and seg.start < end
        for w in seg.words
        if w.end > begin and w.start < end
    )


def _is_echo(mic: AsrSegment, remote: list[AsrSegment], remote_starts: list[float],
             max_len: float, threshold: float) -> bool:
    heard = _heard_text(mic, remote, remote_starts, max_len)
    return bool(heard.strip()) and similarity(mic.text, heard) >= threshold


def drop_echo(segments: list[AsrSegment], threshold: float = 0.6) -> list[AsrSegment]:
    clean = [seg for seg in segments if not is_hallucination(seg.text)]
    remote = sorted((seg for seg in clean if seg.track == "sys"), key=lambda s: s.start)
    remote_starts = [s.start for s in remote]
    max_len = max((s.end - s.start for s in remote), default=0.0)
    return [seg for seg in clean if seg.track == "sys" or not _is_echo(seg, remote, remote_starts, max_len, threshold)]
