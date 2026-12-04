"""Трей-приложение: горячая клавиша → запись созвона → окно числа собеседников → txt в «Загрузках»."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from call_recorder.asr_openvino import OpenVinoWhisper
from call_recorder.audio_source import AudioSource
from call_recorder.call_session import CallSession
from call_recorder.config import Config, ConfigError, default_config, load_config
from call_recorder.controller import Controller
from call_recorder.cpu_budget import apply_process_limits
from call_recorder.device_watch import DefaultDeviceWatch
from call_recorder.hotkey import HotkeyListener
from call_recorder.models import Track
from call_recorder.paths import app_data_dir, models_dir
from call_recorder.pyaudio_source import PortAudioHost, PyAudioSource
from call_recorder.recovery import recover_sessions
from call_recorder.runtime import acquire_single_instance, setup_logging, show_message
from call_recorder.session import find_unfinished
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.speakers_dialog import SpeakersDialog
from call_recorder.transcriber import SharedTranscriber, load_engine
from call_recorder.tray import TrayIcon

log = logging.getLogger("app")
ASR_MODEL = "whisper-large-v3-turbo-int8-ov"


class App:
    def __init__(self, cfg: Config, config_problem: str | None) -> None:
        self._cfg = cfg
        self._config_problem = config_problem
        self._models = models_dir()
        self._host = PortAudioHost()
        self._asr = SharedTranscriber()
        self._embedder = SpeakerEmbedder(self._models / "wespeaker_resnet34.onnx")
        self._dialog = SpeakersDialog()
        self._last: Path | None = None
        # Снимок до первой записи: созвон, начатый после запуска, восстановление не тронет
        self._unfinished = find_unfinished(cfg.recordings_dir)
        self._tray = TrayIcon(cfg.hotkey, self._toggle, self._toggle_pause, self._open_last, self._open_folder,
                              self._quit)
        self._controller: Controller[CallSession] = Controller(self._start_call, self._stop_call,
                                                               self._tray.set_state, self._start_failed)
        self._hotkey = HotkeyListener(cfg.hotkey, self._toggle)

    def run(self) -> None:
        self._dialog.start()
        threading.Thread(target=self._load_and_recover, name="startup", daemon=True).start()
        try:
            self._hotkey.start()
        except RuntimeError as exc:
            self._tray.notify("Горячая клавиша не работает", f"{exc}. Запись — через меню значка.")
        if self._config_problem:
            self._tray.notify("Ошибка в config.toml", f"{self._config_problem}. Взяты настройки по умолчанию.")
        self._tray.run()

    def _toggle(self) -> None:
        self._controller.toggle()

    def _toggle_pause(self) -> None:
        call = self._controller.current()
        if call is None:
            return
        try:
            paused = call.toggle_pause()
        except RuntimeError as exc:
            log.warning("пауза не переключена: %s", exc)
            return
        self._tray.set_paused(paused)

    def _load_and_recover(self) -> None:
        problem = load_engine(self._asr, lambda: OpenVinoWhisper(self._models / ASR_MODEL, self._cfg.asr_device, "ru"))
        if problem is not None:
            self._tray.notify("Распознавание недоступно", f"{problem}. Записи сохраняются и расшифруются позже.")
            return
        if not self._unfinished:
            return
        self._tray.notify("Дособираю незавершённый созвон…", f"Найдено: {len(self._unfinished)}")
        embedder = SpeakerEmbedder(self._models / "wespeaker_resnet34.onnx")
        ready = recover_sessions(self._unfinished, self._cfg.output_dir, self._asr, embedder,
                                 self._models / "silero_vad.onnx", self._cfg.echo_similarity)
        for path in ready:
            self._done(path)
        if len(ready) < len(self._unfinished):
            self._tray.notify("Не все созвоны дособраны",
                              f"Не удалось: {len(self._unfinished) - len(ready)}. Записи: {self._cfg.recordings_dir}")

    def _source(self, track: Track) -> AudioSource:
        if track == "mic":
            return PyAudioSource(self._host, "mic", self._cfg.mic_device_hint)
        return PyAudioSource(self._host, "loopback")

    def _start_call(self) -> CallSession:
        watch = DefaultDeviceWatch()
        call = CallSession(self._cfg, self._source, self._asr, self._embedder, self._models / "silero_vad.onnx",
                           device_changed=watch.changed, refresh_host=self._host.refresh)
        call.start()
        self._tray.notify("Запись идёт", f"{self._cfg.hotkey} — остановить")
        return call

    def _start_failed(self, reason: str) -> None:
        self._tray.notify("Запись не началась", reason)

    def _stop_call(self, call: CallSession) -> None:
        try:
            call.stop()
            if self._asr.error is not None:
                call.park()
                self._tray.notify("Запись сохранена", "Распознавание недоступно — расшифрую при следующем запуске.")
                return
            speakers = self._dialog.ask(self._cfg.speakers_dialog_timeout_s)
            self._done(call.finish(speakers))
        except Exception as exc:
            log.exception("созвон не собран")
            self._tray.notify("Расшифровка не собрана", f"{exc}. Запись сохранена: {call.session.root}")

    def _done(self, path: Path) -> None:
        self._last = path
        self._tray.set_has_last(True)
        self._tray.notify("Расшифровка готова", path.name)

    def _open_last(self) -> None:
        if self._last is not None and self._last.is_file():
            os.startfile(self._last)

    def _open_folder(self) -> None:
        self._cfg.recordings_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(self._cfg.recordings_dir)

    def _quit(self) -> None:
        call = self._controller.current()
        if call is not None:
            # Файлы закрываются сразу; текст дособерётся при следующем запуске
            call.stop()
        self._hotkey.stop()
        self._dialog.stop()


def main() -> None:
    setup_logging(app_data_dir() / "logs")
    if not acquire_single_instance():
        show_message("Call Recorder уже запущен — значок в трее.")
        return
    apply_process_limits()
    problem: str | None = None
    try:
        cfg = load_config(app_data_dir() / "config.toml")
    except ConfigError as exc:
        log.error("config.toml: %s", exc)
        cfg, problem = default_config(), str(exc)
    App(cfg, problem).run()
