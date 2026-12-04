"""Нормализация текста и распознавание типичных галлюцинаций Whisper."""
from call_recorder.text_cleanup import is_hallucination, normalize, similarity


def test_normalize_handles_yo_and_punctuation() -> None:
    assert normalize("Ещё, раз!") == "еще раз"
    assert normalize("  Привет —   мир...  ") == "привет мир"


def test_similarity_of_near_identical_phrases_is_high() -> None:
    assert similarity("Давайте обсудим план работ.", "давайте обсудим план работы") >= 0.9


def test_similarity_of_different_phrases_is_low() -> None:
    assert similarity("давайте обсудим план", "да, согласен") < 0.6  # ниже порога эха из спеки


def test_similarity_with_empty_text_is_zero() -> None:
    assert similarity("", "что-то") == 0.0


def test_whisper_hallucinations_detected() -> None:
    for text in ("Продолжение следует...", "Субтитры сделал DimaTorzok", "Спасибо за просмотр!",
                 "Редактор субтитров А.Синецкая", "Подписывайтесь на канал", "  ...  "):
        assert is_hallucination(text), text


def test_real_speech_is_not_hallucination() -> None:
    for text in ("Спасибо, понял", "Продолжаем обсуждение бюджета", "Субботу не трогаем"):
        assert not is_hallucination(text), text
