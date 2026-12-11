"""Нормализация текста после ASR: без моделей и без изменения смысла."""
from call_recorder.text_normalize import normalize_text


def test_removes_fillers_and_capitalizes() -> None:
    assert normalize_text("ну, ээ, я я думаю") == "Я думаю"


def test_collapses_repeated_words_and_fixes_spaces() -> None:
    assert normalize_text("это это  тест ,  работает !") == "Это тест, работает!"


def test_does_not_add_punctuation_that_was_not_there() -> None:
    assert normalize_text("просто текст") == "Просто текст"


def test_empty_text_stays_empty() -> None:
    assert normalize_text("  ну, ээ  ") == ""
