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
    "подписывайтесь на канал",
    "ставьте лайки",
    "dimatorzok",
)
_NON_WORD = re.compile(r"[^\w\s]+")
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    lowered = text.lower().replace("ё", "е")
    return _SPACES.sub(" ", _NON_WORD.sub(" ", lowered)).strip()


def similarity(a: str, b: str) -> float:
    left, right = normalize(a), normalize(b)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def is_hallucination(text: str) -> bool:
    norm = normalize(text)
    return not norm or any(norm.startswith(phrase) for phrase in HALLUCINATIONS)
