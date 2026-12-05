"""Напоминания о долгой паузе и долгой тишине («забыл остановить запись»)."""
from call_recorder.idle_watch import InactivityMonitor


class _FakeCall:
    def __init__(self, paused: bool = False, paused_since: float | None = None, last_speech_at: float = 0.0) -> None:
        self.paused = paused
        self.paused_since = paused_since
        self.last_speech_at = last_speech_at


def test_long_pause_notifies_periodically_without_spam() -> None:
    now = 0.0
    events: list[tuple[str, int]] = []
    call = _FakeCall(paused=True, paused_since=0.0)
    mon = InactivityMonitor(pause_reminder_min=15, idle_silence_min=20,
                            on_pause_long=lambda m: events.append(("pause", m)),
                            on_silence_long=lambda m: events.append(("silence", m)),
                            clock=lambda: now)
    now = 14 * 60.0
    mon.check(call)
    assert events == []

    now = 15 * 60.0
    mon.check(call)
    assert events == [("pause", 15)]

    now = 20 * 60.0  # ещё не прошёл следующий 15-минутный интервал
    mon.check(call)
    assert events == [("pause", 15)]

    now = 30 * 60.0
    mon.check(call)
    assert events == [("pause", 15), ("pause", 30)]


def test_long_silence_notifies_and_resets_after_speech() -> None:
    now = 0.0
    events: list[tuple[str, int]] = []
    call = _FakeCall(paused=False, last_speech_at=0.0)
    mon = InactivityMonitor(pause_reminder_min=15, idle_silence_min=20,
                            on_pause_long=lambda m: events.append(("pause", m)),
                            on_silence_long=lambda m: events.append(("silence", m)),
                            clock=lambda: now)
    now = 21 * 60.0
    mon.check(call)
    assert events == [("silence", 21)]

    # Пошла речь — сброс таймера тишины
    call.last_speech_at = 22 * 60.0
    now = 30 * 60.0
    mon.check(call)
    assert events == [("silence", 21)]

    now = 42 * 60.0
    mon.check(call)
    assert events == [("silence", 21), ("silence", 20)]


def test_zero_minutes_disables_reminders() -> None:
    now = 99999.0
    events: list[str] = []
    mon = InactivityMonitor(pause_reminder_min=0, idle_silence_min=0,
                            on_pause_long=lambda _: events.append("pause"),
                            on_silence_long=lambda _: events.append("silence"),
                            clock=lambda: now)
    mon.check(_FakeCall(paused=True, paused_since=0.0))
    mon.check(_FakeCall(paused=False, last_speech_at=0.0))
    assert events == []
