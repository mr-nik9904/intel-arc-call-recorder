"""Склейка слов из распознавания с отрезками диаризации в реплики по спикерам."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field

from call_recorder.models import SpeakerTurn, Word

# Пауза дольше 2 с — новая реплика; монолог без пауз режется на абзацы не длиннее ~30 с
MERGE_GAP_S = 2.0
MAX_LINE_S = 30.0


@dataclass
class Utterance:
    speaker: int
    start: float
    end: float
    words: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(self.words).strip()


def continues(prev_start: float, prev_end: float, start: float, end: float) -> bool:
    """Речь [start, end] того же человека продолжает реплику [prev_start, prev_end]."""
    return start - prev_end < MERGE_GAP_S and end - prev_start <= MAX_LINE_S


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


class _TurnIndex:
    """Индекс отрезков спикеров для O(log T) поиска перекрытия/ближайшего спикера."""

    def __init__(self, turns: list[SpeakerTurn]) -> None:
        self._turns = sorted(turns, key=lambda t: t.start)
        self._starts = [t.start for t in self._turns]
        self._max_len = max((t.end - t.start for t in self._turns), default=0.0)

    def lookup(self, word: Word) -> int | None:
        if not self._turns:
            return None
        # Кандидаты на перекрытие: start < word.end и start >= word.start - max_len
        lo = bisect_left(self._starts, word.start - self._max_len)
        hi = bisect_left(self._starts, word.end)
        best_ov = 0.0
        best_spk: int | None = None
        for idx in range(max(0, lo - 1), min(len(self._turns), hi + 1)):
            turn = self._turns[idx]
            ov = _overlap(word.start, word.end, turn.start, turn.end)
            if ov > best_ov:
                best_ov = ov
                best_spk = turn.speaker
        if best_spk is not None:
            return best_spk
        mid = (word.start + word.end) / 2
        pos = bisect_left(self._starts, mid)
        left = max(0, pos - 2)
        right = min(len(self._turns), pos + 2)
        # На случай длинного отрезка слева проверяем и окрестность lo
        candidates = self._turns[left:right]
        if 0 < lo <= left:
            candidates = self._turns[max(0, lo - 1) : lo + 1] + candidates
        nearest = min(candidates, key=lambda t: min(abs(mid - t.start), abs(mid - t.end)))
        return nearest.speaker


def speaker_for_word(word: Word, turns: list[SpeakerTurn]) -> int | None:
    """Спикер с максимальным перекрытием; если перекрытия нет — ближайший по времени."""
    return _TurnIndex(turns).lookup(word)


def build_utterances(words: list[Word], turns: list[SpeakerTurn]) -> list[Utterance]:
    """Подряд идущие слова одного спикера без долгих пауз объединяются в одну реплику."""
    index = _TurnIndex(turns)
    result: list[Utterance] = []
    for word in words:
        speaker = index.lookup(word)
        label = speaker if speaker is not None else -1
        last = result[-1] if result else None
        if last and last.speaker == label and continues(last.start, last.end, word.start, word.end):
            last.words.append(word.text)
            last.end = word.end
            continue
        result.append(Utterance(speaker=label, start=word.start, end=word.end, words=[word.text]))
    return result


def smooth(utterances: list[Utterance], max_blip_sec: float = 1.0, max_blip_words: int = 2) -> list[Utterance]:
    """Короткая вставка «чужого» спикера посреди речи одного человека — ошибка диаризации,
    её слова возвращаются этому человеку. Короткий ответ между РАЗНЫМИ спикерами не трогаем."""
    result: list[Utterance] = []
    i = 0
    while i < len(utterances):
        cur = utterances[i]
        nxt = utterances[i + 1] if i + 1 < len(utterances) else None
        is_blip = (cur.end - cur.start) <= max_blip_sec and len(cur.words) <= max_blip_words
        prev = result[-1] if result else None
        if (prev and nxt and is_blip and prev.speaker == nxt.speaker != cur.speaker
                and nxt.start - cur.end < MERGE_GAP_S and continues(prev.start, prev.end, cur.start, nxt.end)):
            prev.words.extend(cur.words + nxt.words)
            prev.end = nxt.end
            i += 2
            continue
        if prev and prev.speaker == cur.speaker and continues(prev.start, prev.end, cur.start, cur.end):
            prev.words.extend(cur.words)
            prev.end = cur.end
        else:
            result.append(Utterance(cur.speaker, cur.start, cur.end, list(cur.words)))
        i += 1
    return result


def renumber_by_first_appearance(utterances: list[Utterance]) -> dict[int, int]:
    """Номера спикеров по порядку первого появления: 1, 2, 3…"""
    mapping: dict[int, int] = {}
    for utt in utterances:
        if utt.speaker not in mapping:
            mapping[utt.speaker] = len(mapping) + 1
    return mapping


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"
