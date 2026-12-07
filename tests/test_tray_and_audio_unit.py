"""Юнит-тесты TrayIcon, PyAudioSource (мок PortAudio) и cpu_budget (работают без железа в CI)."""
from __future__ import annotations

import threading
from typing import Any

import pytest

from call_recorder import cpu_budget, pyaudio_source
from call_recorder import tray as tray_mod


class _FakeIcon:
    def __init__(self, name: str, icon: Any, title: str, menu: Any) -> None:
        self.icon = icon
        self.title = title
        self.menu = menu
        self.stopped = False
        self.updated = 0
        self.notifications: list[tuple[str, str]] = []

    def run(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True

    def update_menu(self) -> None:
        self.updated += 1

    def notify(self, text: str, title: str) -> None:
        self.notifications.append((title, text))


def test_tray_states_pause_and_english_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tray_mod.pystray, "Icon", _FakeIcon)
    quit_called: list[bool] = []
    icon = tray_mod.TrayIcon(
        "ctrl+alt+r", lambda: None, lambda: None, lambda: None, lambda: None,
        lambda: quit_called.append(True), ui_lang="en",
    )
    assert "Start recording" in icon._toggle_text("ctrl+alt+r")
    icon.set_state("recording")
    assert "Stop recording" in icon._toggle_text("ctrl+alt+r")
    icon.set_paused(True)
    assert icon._pause_text() == "Resume recording"
    icon.set_state("finalizing")
    assert icon._pause_text() == "Pause"
    icon.set_has_last(True)
    assert icon._has_last_transcript() is True
    icon._quit()
    assert quit_called == [True]
    assert icon._icon.stopped  # type: ignore[attr-defined]


class _SynchronousMenuIcon(_FakeIcon):
    """Как pystray на Windows: update_menu синхронно вычисляет лямбды меню."""

    def update_menu(self) -> None:
        self.updated += 1
        if self.menu:
            for item in self.menu:
                _ = item.text
                _ = item.enabled


def test_state_change_does_not_deadlock_on_synchronous_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Смена состояния не должна удерживать lock трея, пока pystray собирает меню:
    лямбды пунктов берут тот же lock и на реальном pystray это даёт дедлок
    «идёт запись» без старта записи."""
    monkeypatch.setattr(tray_mod.pystray, "Icon", _SynchronousMenuIcon)
    icon = tray_mod.TrayIcon(
        "ctrl+alt+r", lambda: None, lambda: None, lambda: None, lambda: None,
        lambda: None, ui_lang="ru",
    )
    done = threading.Event()

    def change_state() -> None:
        icon.set_state("recording")
        icon.set_paused(True)
        icon.set_paused(False)
        icon.set_state("idle")
        done.set()

    worker = threading.Thread(target=change_state, name="test-tray-state", daemon=True)
    worker.start()
    worker.join(3.0)
    assert not worker.is_alive(), "смена состояния зависла: lock удерживается во время update_menu"
    assert done.is_set()


class _FakeStream:
    def __init__(self, fail_stop: bool = False) -> None:
        self.fail_stop = fail_stop
        self.closed = False

    def stop_stream(self) -> None:
        if self.fail_stop:
            raise OSError("device unplugged")

    def close(self) -> None:
        self.closed = True

    def is_active(self) -> bool:
        return True


class _FakePyAudio:
    def __init__(self, devices: list[dict[str, Any]], fail_terminate: bool = False) -> None:
        self._devices = devices
        self._fail_terminate = fail_terminate
        self.terminated = False
        self.last_stream: _FakeStream | None = None

    def get_host_api_info_by_type(self, api_type: int) -> dict[str, int]:
        return {"index": 0}

    def get_device_info_generator_by_host_api(self, host_api_index: int) -> Any:
        return iter(self._devices)

    def get_default_wasapi_device(self, d_in: bool = True) -> dict[str, Any]:
        return self._devices[0]

    def get_default_wasapi_loopback(self) -> dict[str, Any]:
        return self._devices[1]

    def open(self, **kwargs: Any) -> _FakeStream:
        self.last_stream = _FakeStream(fail_stop=True)
        return self.last_stream

    def terminate(self) -> None:
        self.terminated = True
        if self._fail_terminate:
            raise RuntimeError("terminate boom")


def test_pyaudio_find_devices_and_safe_stop_on_unplug(monkeypatch: pytest.MonkeyPatch) -> None:
    devices = [
        {"index": 0, "name": "USB Mic Pro", "maxInputChannels": 1, "defaultSampleRate": 48000.0,
         "isLoopbackDevice": False},
        {"index": 1, "name": "Headphones [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000.0,
         "isLoopbackDevice": True},
    ]
    created: list[_FakePyAudio] = []

    def factory() -> _FakePyAudio:
        pa = _FakePyAudio(devices, fail_terminate=(len(created) == 0))
        created.append(pa)
        return pa

    monkeypatch.setattr(pyaudio_source, "ensure_com", lambda: None)
    monkeypatch.setattr(pyaudio_source.pyaudio, "PyAudio", factory)

    host = pyaudio_source.PortAudioHost()
    host.refresh()  # даже если terminate() бросил ошибку, новый PyAudio создан
    assert len(created) == 2

    src = pyaudio_source.PyAudioSource(host, "loopback", device_hint="Headphones")
    assert src.format.channels == 2
    src.start(lambda _: None, lambda _: None)
    src.stop()  # stop_stream падает, но close() всё равно вызывается
    assert created[-1].last_stream is not None
    assert created[-1].last_stream.closed is True

    with pytest.raises(LookupError, match="Missing"):
        pyaudio_source.PyAudioSource(host, "loopback", device_hint="Missing")
    host.close()


def test_cpu_budget_env_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CALL_RECORDER_CPU_SHARE", raising=False)
    monkeypatch.delenv("LBS_CPU_SHARE", raising=False)
    assert cpu_budget.cpu_share() == cpu_budget.DEFAULT_SHARE

    monkeypatch.setenv("LBS_CPU_SHARE", "0.5")
    assert cpu_budget.cpu_share() == 0.5

    monkeypatch.setenv("CALL_RECORDER_CPU_SHARE", "2.5")
    assert cpu_budget.cpu_share() == 1.0  # clamped

    monkeypatch.setenv("CALL_RECORDER_CPU_SHARE", "not-a-number")
    assert cpu_budget.cpu_share() == cpu_budget.DEFAULT_SHARE
    assert cpu_budget.cpu_threads() >= 2
