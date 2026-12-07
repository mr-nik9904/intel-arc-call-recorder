"""Одна клавиша: старт → стоп; следующий созвон можно начать, пока прошлый собирается."""
import threading

from call_recorder.controller import Controller, ControllerState


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Calls:
    """Старт возвращает номер созвона; стоп ждёт release, пока его не отпустят (имитация сборки)."""

    def __init__(self) -> None:
        self.started = 0
        self.stopped: list[int] = []
        self.states: list[ControllerState] = []
        self.errors: list[str] = []
        self.release = threading.Event()
        self.release.set()
        self.start_gate = threading.Event()
        self.start_gate.set()

    def start(self) -> int:
        self.start_gate.wait(5)
        self.started += 1
        return self.started

    def stop(self, call: int) -> None:
        self.release.wait(5)
        self.stopped.append(call)


def _controller(calls: Calls, clock: Clock) -> Controller[int]:
    return Controller(calls.start, calls.stop, calls.states.append, calls.errors.append, clock=clock)


def test_toggle_starts_then_stops_that_call() -> None:
    calls, clock = Calls(), Clock()
    ctl = _controller(calls, clock)
    ctl.toggle()
    assert (ctl.state, calls.started) == ("recording", 1)
    clock.now = 5
    ctl.toggle()
    ctl.wait_idle(2)
    assert calls.stopped == [1]
    assert ctl.state == "idle"
    assert calls.states == ["recording", "finalizing", "idle"]


def test_new_call_can_start_while_previous_is_finalizing() -> None:
    calls, clock = Calls(), Clock()
    ctl = _controller(calls, clock)
    calls.release.clear()
    ctl.toggle()
    clock.now = 5
    ctl.toggle()
    assert ctl.state == "finalizing"
    clock.now = 10
    ctl.toggle()
    assert (ctl.state, calls.started) == ("recording", 2)
    calls.release.set()
    clock.now = 15
    ctl.toggle()
    ctl.wait_idle(2)
    assert sorted(calls.stopped) == [1, 2]


def test_press_while_starting_is_ignored() -> None:
    calls, clock = Calls(), Clock()
    ctl = _controller(calls, clock)
    calls.start_gate.clear()
    starter = threading.Thread(target=ctl.toggle)
    starter.start()
    while ctl.state != "recording":
        pass
    clock.now = 5  # антидребезг прошёл, а старт ещё идёт (BT-гарнитура переключается)
    ctl.toggle()
    calls.start_gate.set()
    starter.join(2)
    assert (calls.started, calls.stopped, ctl.state) == (1, [], "recording")
    assert ctl.current() == 1


def test_double_press_starts_once_and_keeps_recording() -> None:
    calls, clock = Calls(), Clock()
    ctl = _controller(calls, clock)
    threads = [threading.Thread(target=ctl.toggle) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert (ctl.state, calls.started, calls.stopped) == ("recording", 1, [])


def test_failed_start_returns_to_idle_and_reports() -> None:
    states: list[ControllerState] = []
    errors: list[str] = []

    def broken() -> int:
        raise OSError("нет микрофона")

    ctl: Controller[int] = Controller(broken, lambda call: None, states.append, errors.append, clock=Clock())
    ctl.toggle()
    assert ctl.state == "idle"
    assert states == ["recording", "idle"]
    assert errors and "нет микрофона" in errors[0]


def test_unexpected_start_error_returns_to_idle_and_reports() -> None:
    """Любая ошибка старта, не только OSError/RuntimeError, не должна оставлять «идёт запись»."""
    states: list[ControllerState] = []
    errors: list[str] = []

    def broken() -> int:
        raise TypeError("meta.json")

    ctl: Controller[int] = Controller(broken, lambda call: None, states.append, errors.append, clock=Clock())
    ctl.toggle()
    assert ctl.state == "idle"
    assert states == ["recording", "idle"]
    assert errors and "meta.json" in errors[0]


def test_wait_started_waits_for_start_to_finish() -> None:
    calls, clock = Calls(), Clock()
    ctl = _controller(calls, clock)
    calls.start_gate.clear()
    starter = threading.Thread(target=ctl.toggle)
    starter.start()
    while ctl.state != "recording":
        pass
    assert ctl.wait_started(0.1) is False
    calls.start_gate.set()
    starter.join(2)
    assert ctl.wait_started(1.0) is True
    assert ctl.current() == 1


def test_on_state_does_not_hold_controller_lock() -> None:
    """Колбэк UI не должен вызываться под _lock контроллера (иначе риск deadlock с треем)."""
    clock = Clock()
    other_thread_ok = threading.Event()
    ctl_ref: list[Controller[int]] = []

    def on_state(state: ControllerState) -> None:
        if state == "recording":
            def probe() -> None:
                _ = ctl_ref[0].state
                other_thread_ok.set()

            th = threading.Thread(target=probe)
            th.start()
            th.join(1.0)

    ctl: Controller[int] = Controller(lambda: 1, lambda _: None, on_state, lambda _: None, clock=clock)
    ctl_ref.append(ctl)
    ctl.toggle()
    assert other_thread_ok.is_set()
