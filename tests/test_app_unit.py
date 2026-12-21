"""Юнит-тесты App: fallback GPU→CPU, один экземпляр embedder и корректный _quit."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from call_recorder import app as app_mod
from call_recorder.config import Config
from call_recorder.models import Samples, Word


class _DummyHost:
    def __init__(self) -> None:
        self.closed = False

    def refresh(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _DummyEmbedder:
    instances = 0

    def __init__(self, path: Path) -> None:
        _DummyEmbedder.instances += 1


class _DummyDialog:
    def __init__(self, ui_lang: str = "ru") -> None:
        self.stopped = False

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True

    def ask(self, timeout_s: int) -> int | None:
        return None


class _DummyTray:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.notices: list[tuple[str, str]] = []
        self.states: list[str] = []

    def run(self) -> None:
        pass

    def set_state(self, state: str) -> None:
        self.states.append(state)

    def set_paused(self, paused: bool) -> None:
        pass

    def set_has_last(self, value: bool) -> None:
        pass

    def notify(self, title: str, text: str) -> None:
        self.notices.append((title, text))


class _DummyHotkey:
    def __init__(self, text: str, cb: Any) -> None:
        self.stopped = False

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped = True


def _cfg(tmp_path: Path, asr_device: str = "GPU") -> Config:
    return Config(
        hotkey="ctrl+alt+r",
        recordings_dir=tmp_path / "recs",
        output_dir=tmp_path / "out",
        speakers_dialog_timeout_s=5,
        asr_device=asr_device,
        mic_device_hint="",
        echo_similarity=0.6,
        min_speech_rms=0.005,
    )


def _patch_app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _DummyEmbedder.instances = 0
    monkeypatch.setattr(app_mod, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(app_mod, "PortAudioHost", _DummyHost)
    monkeypatch.setattr(app_mod, "SpeakerEmbedder", _DummyEmbedder)
    monkeypatch.setattr(app_mod, "SpeakersDialog", _DummyDialog)
    monkeypatch.setattr(app_mod, "TrayIcon", _DummyTray)
    monkeypatch.setattr(app_mod, "HotkeyListener", _DummyHotkey)


def test_startup_without_unfinished_does_not_load_models(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_app(monkeypatch, tmp_path)
    attempts: list[tuple[str, str]] = []

    class _FakeWhisper:
        def __init__(self, model_dir: Path, device: str, language: str) -> None:
            attempts.append((device, language))

        def transcribe(self, samples: Samples) -> list[Word]:
            return []

    monkeypatch.setattr(app_mod, "SubprocessTranscriber", _FakeWhisper)
    application = app_mod.App(_cfg(tmp_path), None)
    application._load_and_recover()

    assert attempts == []
    assert _DummyEmbedder.instances == 0
    assert not application._asr.is_loaded
    assert application._embedder is None


def test_gpu_failure_falls_back_to_cpu_and_notifies(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_app(monkeypatch, tmp_path)
    attempts: list[tuple[str, str]] = []
    closed: list[bool] = []

    class _FakeWhisper:
        def __init__(self, model_dir: Path, device: str, language: str) -> None:
            attempts.append((device, language))
            if device == "GPU":
                raise RuntimeError("GPU driver missing")

        def transcribe(self, samples: Samples) -> list[Word]:
            return []

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(app_mod, "SubprocessTranscriber", _FakeWhisper)
    monkeypatch.setattr(app_mod, "recover_sessions", lambda *args, **kwargs: [])
    application = app_mod.App(_cfg(tmp_path, asr_device="GPU"), None)
    application._unfinished = [object()]  # type: ignore[list-item]
    application._load_and_recover()

    assert attempts == [("GPU", "ru"), ("CPU", "ru")]
    assert application._asr.error is None
    assert not application._asr.is_loaded  # после восстановления движок выгружен
    assert closed == [True]
    assert _DummyEmbedder.instances == 1
    assert application._embedder is None
    assert any("CPU" in title for title, _ in application._tray.notices)  # type: ignore[attr-defined]


def test_models_are_unloaded_after_last_user(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_app(monkeypatch, tmp_path)

    class _FakeWhisper:
        def __init__(self, model_dir: Path, device: str, language: str) -> None:
            self.closed = False
            engines.append(self)

        def transcribe(self, samples: Samples) -> list[Word]:
            return []

        def close(self) -> None:
            self.closed = True

    engines: list[_FakeWhisper] = []
    monkeypatch.setattr(app_mod, "SubprocessTranscriber", _FakeWhisper)
    application = app_mod.App(_cfg(tmp_path), None)
    application._acquire_models()
    application._get_embedder()
    application._preload_asr()
    assert application._asr.is_loaded
    assert engines and engines[0].closed is False

    application._acquire_models()
    application._release_models()
    assert application._asr.is_loaded  # второй пользователь ещё работает
    assert engines[0].closed is False

    application._release_models()
    assert not application._asr.is_loaded
    assert engines[0].closed is True
    assert application._embedder is None


def test_preload_finishing_after_last_user_unloads_itself(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_app(monkeypatch, tmp_path)
    entered = threading.Event()
    gate = threading.Event()

    class _FakeWhisper:
        def __init__(self, model_dir: Path, device: str, language: str) -> None:
            entered.set()
            gate.wait(3)
            self.closed = False
            engines.append(self)

        def transcribe(self, samples: Samples) -> list[Word]:
            return []

        def close(self) -> None:
            self.closed = True

    engines: list[_FakeWhisper] = []
    monkeypatch.setattr(app_mod, "SubprocessTranscriber", _FakeWhisper)
    application = app_mod.App(_cfg(tmp_path), None)
    application._acquire_models()
    worker = threading.Thread(target=application._preload_asr)
    worker.start()
    assert entered.wait(2)
    application._release_models()  # пользователей не осталось, но загрузка ещё идёт
    gate.set()
    worker.join(3)
    assert not worker.is_alive()
    assert engines and engines[0].closed is True
    assert not application._asr.is_loaded


def test_quit_parks_active_call_and_closes_resources(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _patch_app(monkeypatch, tmp_path)
    application = app_mod.App(_cfg(tmp_path), None)
    events: list[str] = []

    class _FakeCall:
        def stop(self) -> float:
            events.append("stop")
            return 1.0

        def park(self) -> None:
            events.append("park")

    application._controller._current = _FakeCall()  # type: ignore[assignment]
    application._quit()
    assert events == ["stop", "park"]
    assert application._host.closed  # type: ignore[attr-defined]
    assert application._hotkey.stopped  # type: ignore[attr-defined]
    assert application._dialog.stopped  # type: ignore[attr-defined]


def test_quit_while_start_is_in_progress_stops_the_started_call(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    _patch_app(monkeypatch, tmp_path)
    gate = threading.Event()
    events: list[str] = []

    class _FakeCall:
        def stop(self) -> float:
            events.append("stop")
            return 0.0

        def park(self) -> None:
            events.append("park")

    def gated_start(self: app_mod.App) -> _FakeCall:
        gate.wait(5)
        return _FakeCall()

    monkeypatch.setattr(app_mod.App, "_start_call", gated_start)
    application = app_mod.App(_cfg(tmp_path), None)
    monkeypatch.setattr(application._controller, "wait_idle", lambda timeout: False)

    application._toggle()
    while application._controller.state != "recording":
        pass
    quitter = threading.Thread(target=application._quit)
    quitter.start()
    gate.set()
    quitter.join(3)
    assert not quitter.is_alive()
    assert events == ["stop", "park"]
    assert application._host.closed  # type: ignore[attr-defined]
