"""Без наушников микрофон слышит собеседника — такие реплики не должны стать «Я»."""
from call_recorder.echo import drop_echo
from call_recorder.models import AsrSegment, Track, Word


def _seg(track: Track, start: float, end: float, text: str) -> AsrSegment:
    words = text.split()
    step = (end - start) / len(words)
    return AsrSegment(track, start, end,
                      tuple(Word(start + i * step, start + (i + 1) * step, " " + w) for i, w in enumerate(words)))


def test_echo_of_remote_speech_removed_from_me() -> None:
    remote = _seg("sys", 10, 14, "давайте обсудим план работ")
    echo = _seg("mic", 10.2, 14.1, "давайте обсудим план работы")
    assert drop_echo([remote, echo]) == [remote]


def test_my_own_reply_during_remote_speech_kept() -> None:
    remote = _seg("sys", 10, 14, "давайте обсудим план")
    reply = _seg("mic", 12, 13, "да, согласен")
    assert drop_echo([remote, reply]) == [remote, reply]


def test_same_words_at_different_time_not_echo() -> None:
    remote = _seg("sys", 10, 14, "давайте обсудим план работ")
    repeat = _seg("mic", 30, 33, "давайте обсудим план работ")
    assert drop_echo([remote, repeat]) == [remote, repeat]


def test_echo_split_across_two_remote_segments() -> None:
    first = _seg("sys", 10, 12, "давайте обсудим")
    second = _seg("sys", 12, 15, "план работ на неделю")
    echo = _seg("mic", 10, 15, "давайте обсудим план работ на неделю")
    assert drop_echo([first, second, echo]) == [first, second]


def test_whisper_hallucinations_dropped_on_both_tracks() -> None:
    noise = _seg("sys", 0, 2, "Продолжение следует...")
    credits = _seg("mic", 3, 5, "Субтитры сделал DimaTorzok")
    real = _seg("mic", 6, 7, "Спасибо, понял")
    assert drop_echo([noise, credits, real]) == [real]


def test_threshold_is_configurable() -> None:
    remote = _seg("sys", 10, 14, "давайте обсудим план работ")
    reply = _seg("mic", 12, 13, "да согласен")  # сходство с услышанным ~0.3 — не эхо при пороге 0.6
    assert drop_echo([remote, reply], threshold=0.6) == [remote, reply]
    assert drop_echo([remote, reply], threshold=0.2) == [remote]


def test_partial_echo_of_remote_phrase_removed() -> None:
    remote = _seg("sys", 10, 14, "давайте обсудим план работ")
    partial = _seg("mic", 10, 12, "давайте обсудим")
    assert drop_echo([remote, partial]) == [remote]


def test_echo_of_part_of_long_remote_speech_removed() -> None:
    """Сценарий ревью: собеседник говорит 18 с одним сегментом, микрофон слышит 3 с из середины."""
    long_text = ("итак по плану на квартал у нас три направления это маркетинг разработка и поддержка "
                 "по каждому из них нужен ответственный и бюджет до конца месяца")
    remote = _seg("sys", 0, 18, long_text)
    words = long_text.split()
    start = 18 * words.index("маркетинг") / len(words)
    echo = _seg("mic", start, start + 3, "маркетинг, разработка и поддержка")
    assert drop_echo([remote, echo]) == [remote]


def test_my_reply_during_long_remote_speech_kept() -> None:
    remote = _seg("sys", 0, 18, "итак по плану на квартал у нас три направления это маркетинг разработка и поддержка")
    reply = _seg("mic", 9, 10.5, "да, согласен полностью")
    assert drop_echo([remote, reply]) == [remote, reply]
