"""Защита loopback: переключение на реально звучащее устройство и предупреждения."""
from __future__ import annotations

from collections.abc import Sequence

from call_recorder.audio_guard import AudioGuard
from call_recorder.audio_route import RenderDevice, SessionInfo


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Probe:
    def __init__(self, *snapshots: Sequence[RenderDevice]) -> None:
        self._snapshots = list(snapshots)
        self._last: Sequence[RenderDevice] = snapshots[-1] if snapshots else ()

    def __call__(self) -> Sequence[RenderDevice]:
        if self._snapshots:
            self._last = self._snapshots.pop(0)
        return self._last


def device(name: str, peak: float = 0.0, sessions: tuple[SessionInfo, ...] = ()) -> RenderDevice:
    return RenderDevice(id=name, name=name, peak=peak, sessions=sessions)


def make_guard(probe: Probe, clock: Clock, *, sys_signal: float = 0.0,
               mic_signal: float | None = None, **kwargs: float) -> tuple[AudioGuard, list[str], list[str | None]]:
    switches: list[str] = []
    warnings: list[str | None] = []
    guard = AudioGuard(
        probe=probe, defaults=lambda: frozenset({"HP 24f"}), clock=clock,
        on_switch=lambda dev: switches.append(dev.name),
        on_silent=lambda dev: warnings.append(dev.name if dev is not None else None),
        on_warning=lambda active: warnings.append("on" if active else "off"),
        interval_s=0.0, **kwargs,
    )
    guard.bind(lambda: sys_signal, lambda: clock.now if mic_signal is None else mic_signal)
    guard.start()
    return guard, switches, warnings


def test_switches_to_device_with_actual_signal() -> None:
    clock = Clock()
    default = device("HP 24f")
    buds = device("Buds3 Pro", peak=0.04)
    guard, switches, _ = make_guard(Probe([default], [default, buds]), clock)
    assert guard.current_hint() == "HP 24f"
    clock.now += 1.0
    assert guard.changed() is True
    assert guard.current_hint() == "Buds3 Pro"
    assert switches == ["Buds3 Pro"]


def test_starts_on_active_meeting_device() -> None:
    clock = Clock()
    default = device("HP 24f")
    buds = device("Buds3 Pro", sessions=(SessionInfo(10, "YandexTelemost.exe", True),))
    guard, switches, _ = make_guard(Probe([default, buds]), clock)
    assert guard.current_hint() == "Buds3 Pro"
    assert switches == []


def test_does_not_switch_while_current_device_has_signal() -> None:
    clock = Clock()
    default = device("HP 24f")
    buds = device("Buds3 Pro", peak=0.04)
    guard, switches, _ = make_guard(Probe([default, buds], [default, buds]), clock)
    assert guard.current_hint() == "Buds3 Pro"
    clock.now += 1.0
    assert guard.changed() is False
    assert switches == []


def test_does_not_leave_active_meeting_device_for_louder_music() -> None:
    clock = Clock()
    meeting = device("Buds3 Pro", peak=0.02, sessions=(SessionInfo(10, "YandexTelemost.exe", True),))
    music = device("Realtek", peak=0.10, sessions=(SessionInfo(20, "spotify.exe", True),))
    guard, switches, _ = make_guard(Probe([meeting, music], [meeting, music]), clock)
    assert guard.current_hint() == "Buds3 Pro"
    clock.now += 1.0
    assert guard.changed() is False
    assert switches == []


def test_switches_away_from_silent_meeting_session_when_other_device_has_signal() -> None:
    clock = Clock()
    silent_meeting = device("Buds3 Pro", sessions=(SessionInfo(10, "YandexTelemost.exe", True),))
    other = device("Realtek", peak=0.05, sessions=(SessionInfo(20, "chrome.exe", True),))
    guard, switches, _ = make_guard(Probe([silent_meeting], [silent_meeting, other]), clock)
    assert guard.current_hint() == "Buds3 Pro"
    clock.now += 1.0
    assert guard.changed() is True
    assert guard.current_hint() == "Realtek"
    assert switches == ["Realtek"]


def test_warns_when_device_plays_but_capture_is_silent() -> None:
    clock = Clock()
    device_with_sound = device("Realtek", peak=0.04)
    guard, _, warnings = make_guard(Probe([device_with_sound], [device_with_sound]), clock)
    assert guard.current_hint() == "Realtek"
    clock.now += 6.0
    assert guard.changed() is True
    assert "Realtek" in warnings
    assert "on" in warnings


def test_warns_after_long_silence_when_mic_is_active() -> None:
    clock = Clock()
    default = device("HP 24f")
    guard, _, warnings = make_guard(Probe([default], [default]), clock)
    clock.now += 31.0
    assert guard.changed() is False
    assert None in warnings
    assert "on" in warnings


def test_clears_warning_when_signal_returns() -> None:
    clock = Clock()
    default = device("HP 24f")
    box: dict[str, float] = {"sys": 0.0}
    switches: list[str] = []
    states: list[str | None] = []
    guard = AudioGuard(probe=Probe([default], [default], [default]), defaults=lambda: frozenset({"HP 24f"}),
                       clock=clock, on_switch=lambda dev: switches.append(dev.name),
                       on_warning=lambda active: states.append("on" if active else "off"),
                       interval_s=0.0)
    guard.bind(lambda: box["sys"], lambda: clock.now)
    guard.start()
    clock.now += 31.0
    guard.changed()
    assert states == ["on"]
    box["sys"] = clock.now
    clock.now += 1.0
    guard.changed()
    assert states == ["on", "off"]
