"""Лёгкая нормализация распознанного текста: без моделей и без потери исходных сегментов."""
from __future__ import annotations

import re

# Только однозначные заполнители; «вот», «типа», «короче» могут нести смысл и остаются.
_FILLERS = re.compile(r"(?iu)(?<![\w-])(?:ну|э|эм|ээ)(?![\w-])\s*,?\s*")
_REPEATED = re.compile(r"\b([\w-]+)(?:\s+\1\b)+", re.IGNORECASE)
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
_SPACE_AFTER_PUNCT = re.compile(r"([.!?])([A-Za-zА-Яа-яЁё])")


def normalize_text(text: str) -> str:
    """Убрать заполнители, повторы и лишние пробелы; вернуть аккуратную фразу."""
    value = _SPACE_BEFORE_PUNCT.sub(r"\1", re.sub(r"\s+", " ", text).strip())
    value = _FILLERS.sub("", value)
    value = _REPEATED.sub(r"\1", value)
    value = re.sub(r"\s+", " ", value).strip(" ,")
    value = _SPACE_AFTER_PUNCT.sub(r"\1 \2", value)
    if not value:
        return ""
    return value[0].upper() + value[1:]
