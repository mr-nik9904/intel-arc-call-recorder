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
from call_recorder.i18n import strings
from call_recorder.idle_watch import InactivityMonitor
from call_recorder.models import Track
from call_recorder.paths import app_data_dir, models_dir
from call_recorder.pyaudio_source import PortAudioHost, PyAudioSource
from call_recorder.recovery import recover_sessions
from call_recorder.runtime import acquire_single_instance, setup_logging, show_message
from call_recorder.session import find_unfinished, prune_old_sessions
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.speakers_dialog import SpeakersDialog
from call_recorder.transcriber import SharedTranscriber, load_engine
from call_recorder.tray import TrayIcon

log = logging.getLogger("app")
ASR_MODEL = "whisper-large-v3-turbo-int8-ov"
_WATCH_POLL_S = 15.0


class App:
    def __init__(self, cfg: Config, config_problem: str | None) -> None:
        self._cfg = cfg
        self._tr = strings(cfg.ui_language)
        self._config_problem = config_problem
        self._models = models_dir()
        self._host = PortAudioHost()
        self._asr = SharedTranscriber()
        self._embedder = SpeakerEmbedder(self._models / "wespeaker_resnet34.onnx")
        self._dialog = SpeakersDialog(cfg.ui_language)
        self._last: Path | None = None
        self._stop_watch = threading.Event()
        # Снимок до первой записи: созвон, начатый после запуска, восстановление не тронет
        self._unfinished = find_unfinished(cfg.recordings_dir)
        self._tray = TrayIcon(
            cfg.hotkey, self._toggle, self._toggle_pause, self._open_last, self._open_folder,
            self._quit, ui_lang=cfg.ui_language, on_open_config=self._open_config, on_open_logs=self._open_logs,
        )
        self._controller: Controller[CallSession] = Controller(
            self._start_call, self._stop_call, self._tray.set_state, self._start_failed,
        )
        self._hotkey = HotkeyListener(cfg.hotkey, self._toggle)
        self._idle = InactivityMonitor(
            cfg.pause_reminder_min, cfg.idle_silence_min,
            lambda mins: self._tray.notify(self._tr.notify_long_pause_title,
                                           self._tr.notify_long_pause_body_fmt.format(minutes=mins)),
            lambda mins: self._tray.notify(self._tr.notify_long_silence_title,
                                           self._tr.notify_long_silence_body_fmt.format(minutes=mins)),
        )

    def run(self) -> None:
        self._dialog.start()
        threading.Thread(target=self._load_and_recover, name="startup", daemon=True).start()
        threading.Thread(target=self._watch_inactivity, name="inactivity", daemon=True).start()
        try:
            self._hotkey.start()
        except RuntimeError as exc:
            self._tray.notify(self._tr.notify_hotkey_failed, self._tr.notify_hotkey_hint_fmt.format(exc=exc))
        if self._config_problem:
            self._tray.notify(self._tr.notify_config_err,
                              self._tr.notify_config_defaults_fmt.format(problem=self._config_problem))
        self._tray.run()

    def _watch_inactivity(self) -> None:
        while not self._stop_watch.wait(_WATCH_POLL_S):
            self._idle.check(self._controller.current())

    def _toggle(self) -> None:
        # Не блокируем поток Windows-сообщений хоткея и UI трея во время старта/открытия устройств
        threading.Thread(target=self._controller.toggle, name="toggle", daemon=True).start()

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

    def _create_asr_engine(self) -> OpenVinoWhisper:
        model_path = self._models / ASR_MODEL
        try:
            return OpenVinoWhisper(model_path, self._cfg.asr_device, self._cfg.language)
        except Exception as exc:
            if self._cfg.asr_device != "GPU":
                raise
            log.warning("OpenVINO GPU недоступна (%s), пробую CPU", exc)
            engine = OpenVinoWhisper(model_path, "CPU", self._cfg.language)
            self._tray.notify(self._tr.notify_cpu_fallback_title, self._tr.notify_cpu_fallback_body)
            return engine

    def _load_and_recover(self) -> None:
        if self._cfg.keep_recordings_days > 0:
            prune_old_sessions(self._cfg.recordings_dir, self._cfg.keep_recordings_days)
        problem = load_engine(self._asr, self._create_asr_engine)
        if problem is not None:
            self._tray.notify(self._tr.notify_asr_down_title,
                              self._tr.notify_asr_down_body_fmt.format(problem=problem))
            return
        if not self._unfinished:
            return
        self._tray.notify(self._tr.notify_recovering_title,
                          self._tr.notify_recovering_body_fmt.format(n=len(self._unfinished)))
        rms_map: dict[Track, float] = {"mic": self._cfg.effective_rms("mic"), "sys": self._cfg.effective_rms("sys")}
        ready = recover_sessions(
            self._unfinished, self._cfg.output_dir, self._asr, self._embedder, self._models / "silero_vad.onnx",
            self._cfg.echo_similarity, min_rms=rms_map, ui_lang=self._cfg.ui_language,
            output_format=self._cfg.output_format,
        )
        for path in ready:
            self._done(path)
        if len(ready) < len(self._unfinished):
            self._tray.notify(
                self._tr.notify_recover_partial_title,
                self._tr.notify_recover_partial_body_fmt.format(
                    n=len(self._unfinished) - len(ready), folder=self._cfg.recordings_dir,
                ),
            )

    def _source(self, track: Track) -> AudioSource:
        if track == "mic":
            return PyAudioSource(self._host, "mic", self._cfg.mic_device_hint)
        return PyAudioSource(self._host, "loopback", self._cfg.loopback_device_hint)

    def _start_call(self) -> CallSession:
        watch = DefaultDeviceWatch()
        call = CallSession(self._cfg, self._source, self._asr, self._embedder, self._models / "silero_vad.onnx",
                           device_changed=watch.changed, refresh_host=self._host.refresh)
        call.start()
        self._idle.reset()
        self._tray.notify(self._tr.notify_rec_started_title,
                          self._tr.notify_rec_started_body_fmt.format(hotkey=self._cfg.hotkey))
        return call

    def _start_failed(self, reason: str) -> None:
        self._tray.notify(self._tr.notify_rec_failed_title, reason)

    def _stop_call(self, call: CallSession) -> None:
        try:
            call.stop()
            if self._asr.error is not None:
                call.park()
                self._tray.notify(self._tr.notify_rec_saved_title, self._tr.notify_rec_saved_body)
                return
            speakers = self._dialog.ask(self._cfg.speakers_dialog_timeout_s)
            self._done(call.finish(speakers))
        except Exception as exc:
            log.exception("созвон не собран")
            self._tray.notify(self._tr.notify_finalize_failed_title,
                              self._tr.notify_finalize_failed_body_fmt.format(exc=exc, folder=call.session.root))

    def _done(self, path: Path) -> None:
        self._last = path
        self._tray.set_has_last(True)
        self._tray.notify(self._tr.notify_done_title, path.name)

    def _open_last(self) -> None:
        if self._last is not None and self._last.is_file():
            os.startfile(self._last)

    def _open_folder(self) -> None:
        self._cfg.recordings_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(self._cfg.recordings_dir)

    def _open_config(self) -> None:
        cfg_path = app_data_dir() / "config.toml"
        if not cfg_path.is_file():
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text("# Call Recorder settings\n", encoding="utf-8")
        os.startfile(cfg_path)

    def _open_logs(self) -> None:
        log_dir = app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(log_dir)

    def _quit(self) -> None:
        self._stop_watch.set()
        call = self._controller.current()
        if call is not None:
            try:
                call.stop()
                call.park()
            except Exception:
                log.exception("ошибка остановки записи при выходе")
        self._hotkey.stop()
        self._dialog.stop()
        if call is None:
            self._controller.wait_idle(10.0)
        self._host.close()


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
    try:
        App(cfg, problem).run()
    except Exception as exc:
        log.exception("критическая ошибка запуска")
        log_path = app_data_dir() / "logs" / "app.log"
        show_message(f"Не удалось запустить Call Recorder:\n{exc}\n\nПодробности: {log_path}")
