"""Нормализация текста, сходство фраз и фильтр галлюцинаций Whisper на тишине/шуме."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

# Whisper обучен на субтитрах и на шуме «досочиняет» их служебные строки
HALLUCINATIONS: tuple[str, ...] = (
    "продолжение следует",
    "субтитры сделал",
    "субтитры создавал",
    "субтитры подготовил",
    "редактор субтитров",
    "корректор",
    "спасибо за просмотр",
    "спасибо за внимание",
    "благодарю за внимание",
    "подписывайтесь на канал",
    "ставьте лайки",
    "dimatorzok",
    "thanks for watching",
    "thank you for watching",
    "subscribe to the channel",
    "please subscribe",
    "subtitles by",
    "translated by",
    "amara org",
)
_EXACT_NOISE: frozenset[str] = frozenset({"музыка", "music", "аплодисменты", "applause", "смех", "laughter"})
_NON_WORD = re.compile(r"[^\w\s]+")
_SPACES = re.compile(r"\s+")
_TAIL_PATTERNS = tuple(
    re.compile(rf"[\s,;—\-]+{re.escape(phrase)}[\s.,!?;:…]*$", re.IGNORECASE)
    for phrase in HALLUCINATIONS
)


def normalize(text: str) -> str:
    lowered = text.lower().replace("ё", "е")
    return _SPACES.sub(" ", _NON_WORD.sub(" ", lowered)).strip()


def similarity(a: str, b: str) -> float:
    left, right = normalize(a), normalize(b)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def _is_repetition_loop(tokens: list[str]) -> bool:
    """Петля Whisper: одно и то же слово/пара слов повторяется ≥ 4 раз подряд и занимает ≥ 70% строки."""
    if len(tokens) < 4:
        return False
    for unit_len in (1, 2):
        best = 0
        run = 1
        for i in range(unit_len, len(tokens) - unit_len + 1, unit_len):
            if tokens[i : i + unit_len] == tokens[i - unit_len : i]:
                run += 1
                best = max(best, run)
            else:
                run = 1
        if best >= 4 and (best * unit_len) / len(tokens) >= 0.7:
            return True
    return False


def is_hallucination(text: str) -> bool:
    norm = normalize(text)
    if not norm or norm in _EXACT_NOISE:
        return True
    if any(norm.startswith(phrase) for phrase in HALLUCINATIONS):
        return True
    return _is_repetition_loop(norm.split())


def clean_text(text: str) -> str:
    """Срезать служебную галлюцинацию Whisper, прилипшую к концу нормальной фразы."""
    cleaned = text.strip()
    for pattern in _TAIL_PATTERNS:
        candidate = pattern.sub("", cleaned).strip()
        if candidate != cleaned and normalize(candidate):
            cleaned = candidate
    return cleaned
