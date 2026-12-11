"""Выбор устройства собеседников: реальный звук важнее «устройства по умолчанию»."""
from __future__ import annotations

from call_recorder.audio_route import (
    RenderDevice,
    SessionInfo,
    is_meeting_process,
    remote_audio_missing,
    select_device,
)


def device(name: str, peak: float = 0.0, sessions: tuple[SessionInfo, ...] = (), *,
           id: str | None = None) -> RenderDevice:
    return RenderDevice(id=id or name, name=name, peak=peak, sessions=sessions)


def test_default_is_kept_when_nothing_is_playing() -> None:
    default = device("HP 24f")
    other = device("Realtek", sessions=(SessionInfo(1, "explorer.exe", False),))
    assert select_device([default, other], default_ids=frozenset({"HP 24f"})).id == "HP 24f"


def test_active_telemost_on_other_device_wins_over_silent_default() -> None:
    default = device("HP 24f")
    other = device("Buds3 Pro", sessions=(SessionInfo(10, "YandexTelemost.exe", True),))
    chosen = select_device([default, other], default_ids=frozenset({"HP 24f"}))
    assert chosen is not None
    assert chosen.id == "Buds3 Pro"


def test_peak_on_other_device_wins_even_without_a_meeting_session() -> None:
    default = device("HP 24f")
    other = device("Realtek", peak=0.02)
    chosen = select_device([default, other], default_ids=frozenset({"HP 24f"}))
    assert chosen is not None
    assert chosen.id == "Realtek"


def test_foreground_process_breaks_a_tie() -> None:
    default = device("HP 24f", peak=0.02)
    other = device("Buds3 Pro", peak=0.02, sessions=(SessionInfo(42, "chrome.exe", True),))
    chosen = select_device([default, other], default_ids=frozenset({"HP 24f"}),
                           preferred_pids=frozenset({42}))
    assert chosen is not None
    assert chosen.id == "Buds3 Pro"


def test_idle_non_default_device_does_not_steal_the_route() -> None:
    default = device("HP 24f")
    other = device("Buds3 Pro", sessions=(SessionInfo(10, "chrome.exe", False),))
    chosen = select_device([default, other], default_ids=frozenset({"HP 24f"}))
    assert chosen is not None
    assert chosen.id == "HP 24f"


def test_no_devices_gives_nothing() -> None:
    assert select_device([], default_ids=frozenset()) is None


def test_meeting_process_detection() -> None:
    assert is_meeting_process("YandexTelemost.exe")
    assert is_meeting_process("chrome.exe")
    assert is_meeting_process("ms-teams.exe")
    assert not is_meeting_process("explorer.exe")
    assert not is_meeting_process("pythonw.exe")


def test_remote_audio_missing_only_for_long_digital_silence() -> None:
    assert remote_audio_missing(0.0, 60.0)
    assert not remote_audio_missing(0.0, 10.0)
    assert not remote_audio_missing(0.01, 60.0)
