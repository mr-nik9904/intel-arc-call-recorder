"""Поведение склейки: кто что сказал в итоговой расшифровке."""

from call_recorder.merge import build_utterances, format_timestamp, renumber_by_first_appearance, smooth
from call_recorder.models import SpeakerTurn, Word


def test_dialog_splits_into_replicas_by_speaker() -> None:
    words = [Word(0.0, 0.5, " Привет"), Word(0.5, 1.0, " всем."), Word(2.0, 2.5, " Здорово.")]
    turns = [SpeakerTurn(0.0, 1.2, 7), SpeakerTurn(1.8, 3.0, 3)]
    utts = build_utterances(words, turns)
    assert [u.text for u in utts] == ["Привет всем.", "Здорово."]
    assert [u.speaker for u in utts] == [7, 3]


def test_word_in_pause_goes_to_nearest_speaker() -> None:
    words = [Word(1.3, 1.4, " ага")]
    turns = [SpeakerTurn(0.0, 1.2, 1), SpeakerTurn(5.0, 6.0, 2)]
    assert build_utterances(words, turns)[0].speaker == 1


def test_without_diarization_everything_is_one_unknown_speaker() -> None:
    utts = build_utterances([Word(0, 1, " раз"), Word(1, 2, " два")], [])
    assert len(utts) == 1
    assert utts[0].speaker == -1


def test_empty_audio_gives_empty_transcript() -> None:
    assert build_utterances([], [SpeakerTurn(0, 1, 0)]) == []


def test_speakers_numbered_in_order_of_appearance() -> None:
    turns = [SpeakerTurn(0, 1, 5), SpeakerTurn(1, 2, 2), SpeakerTurn(2, 3, 5)]
    words = [Word(0.1, 0.9, " а"), Word(1.1, 1.9, " б"), Word(2.1, 2.9, " в")]
    assert renumber_by_first_appearance(build_utterances(words, turns)) == {5: 1, 2: 2}


def test_short_blip_inside_one_speech_is_not_a_separate_replica() -> None:
    words = [Word(0.0, 4.0, " тем"), Word(5.0, 5.3, " Но"), Word(5.3, 7.0, " не менее")]
    turns = [SpeakerTurn(0.0, 4.9, 1), SpeakerTurn(4.9, 5.3, 2), SpeakerTurn(5.3, 7.0, 1)]
    utts = smooth(build_utterances(words, turns))
    assert [(u.speaker, u.text) for u in utts] == [(1, "тем Но не менее")]


def test_real_short_answer_between_two_speakers_is_kept() -> None:
    words = [Word(0, 2, " Готово?"), Word(2.5, 2.9, " Да."), Word(3.5, 5, " Отлично.")]
    turns = [SpeakerTurn(0, 2.2, 1), SpeakerTurn(2.3, 3.0, 2), SpeakerTurn(3.2, 5, 3)]
    assert len(smooth(build_utterances(words, turns))) == 3


def test_timestamp_format_for_hour_long_call() -> None:
    assert format_timestamp(3855.4) == "01:04:15"


def test_same_speaker_after_long_silence_is_a_new_replica() -> None:
    """Собеседник замолчал на минуту и заговорил снова — это две реплики, а не одна с началом в прошлом."""
    words = [Word(0.0, 1.0, " алло"), Word(60.0, 61.0, " снова")]
    utts = smooth(build_utterances(words, []))
    assert [(u.start, u.text) for u in utts] == [(0.0, "алло"), (60.0, "снова")]


def test_long_remote_monologue_is_split_into_paragraphs() -> None:
    words = [Word(i * 1.0, i * 1.0 + 0.8, f" слово{i}") for i in range(70)]
    utts = smooth(build_utterances(words, []))
    assert len(utts) == 3
    assert all(u.end - u.start <= 30.0 for u in utts)
