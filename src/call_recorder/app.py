"""Трей-приложение: горячая клавиша → запись созвона → окно числа собеседников → txt в «Загрузках»."""
from __future__ import annotations

import gc
import logging
import threading
from pathlib import Path

from call_recorder.asr_process import SubprocessTranscriber
from call_recorder.audio_guard import AudioGuard
from call_recorder.audio_route import RenderDevice
from call_recorder.audio_source import AudioSource
from call_recorder.call_session import CallSession
from call_recorder.config import Config
from call_recorder.controller import Controller
from call_recorder.hotkey import HotkeyListener
from call_recorder.i18n import strings
from call_recorder.idle_watch import InactivityMonitor
from call_recorder.live_window import LiveWindow
from call_recorder.models import Track
from call_recorder.paths import app_data_dir, models_dir
from call_recorder.pyaudio_source import PortAudioHost, PyAudioSource
from call_recorder.recovery import recover_sessions
from call_recorder.runtime import show_message
from call_recorder.session import find_unfinished, prune_old_sessions
from call_recorder.shell_open import open_path
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.speakers_dialog import SpeakersDialog
from call_recorder.transcriber import SharedTranscriber, Transcriber, load_engine
from call_recorder.tray import TrayIcon
from call_recorder.ui_host import UiHost, ui_host
from call_recorder.ui_theme import enable_high_dpi
from call_recorder.update_check import check_for_update, update_message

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
        self._ui: UiHost = ui_host()
        self._asr = SharedTranscriber()
        self._embedder: SpeakerEmbedder | None = None
        self._models_lock = threading.Lock()
        self._asr_load_lock = threading.Lock()
        self._model_users = 0
        self._dialog = SpeakersDialog(cfg.ui_language)
        self._last: Path | None = None
        self._live: LiveWindow | None = None
        self._stop_watch = threading.Event()
        # Снимок до первой записи: созвон, начатый после запуска, восстановление не тронет
        self._unfinished = find_unfinished(cfg.recordings_dir)
        self._tray = TrayIcon(cfg.hotkey, self._toggle, self._toggle_pause, self._open_last, self._open_folder,
                              self._quit, ui_lang=cfg.ui_language, on_open_config=self._open_config,
                              on_open_logs=self._open_logs)
        self._controller: Controller[CallSession] = Controller(self._start_call, self._stop_call,
                                                               self._tray.set_state, self._start_failed)
        self._hotkey = HotkeyListener(cfg.hotkey, self._toggle)
        self._idle = InactivityMonitor(
            cfg.pause_reminder_min, cfg.idle_silence_min,
            lambda m: self._tray.notify(self._tr.notify_long_pause_title,
                                        self._tr.notify_long_pause_body_fmt.format(minutes=m)),
            lambda m: self._tray.notify(self._tr.notify_long_silence_title,
                                        self._tr.notify_long_silence_body_fmt.format(minutes=m)),
        )

    def run(self) -> None:
        enable_high_dpi()
        self._ui.start()
        self._dialog.start()
        threading.Thread(target=self._load_and_recover, name="startup", daemon=True).start()
        threading.Thread(target=self._watch_inactivity, name="inactivity", daemon=True).start()
        if self._cfg.check_updates:
            threading.Thread(target=self._check_update, name="update", daemon=True).start()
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

    def _check_update(self) -> None:
        if self._stop_watch.wait(10.0):
            return
        info = check_for_update()
        if info is None or self._stop_watch.is_set():
            return
        title, body = update_message(self._cfg.ui_language, info)
        self._tray.notify(title, body)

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
        if self._live is not None:
            self._live.set_paused(paused)

    def _create_asr_engine(self) -> Transcriber:
        model_path = self._models / ASR_MODEL
        try:
            return SubprocessTranscriber(model_path, self._cfg.asr_device, self._cfg.language)
        except Exception as exc:
            if self._cfg.asr_device != "GPU":
                raise
            log.warning("OpenVINO GPU недоступна (%s), пробую CPU", exc)
            engine = SubprocessTranscriber(model_path, "CPU", self._cfg.language)
            self._tray.notify(self._tr.notify_cpu_fallback_title, self._tr.notify_cpu_fallback_body)
            return engine

    def _get_embedder(self) -> SpeakerEmbedder:
        with self._models_lock:
            if self._embedder is None:
                self._embedder = SpeakerEmbedder(self._models / "wespeaker_resnet34.onnx")
            return self._embedder

    def _acquire_models(self) -> None:
        with self._models_lock:
            self._model_users += 1

    def _release_models(self) -> None:
        embedder: SpeakerEmbedder | None = None
        with self._models_lock:
            self._model_users = max(0, self._model_users - 1)
            if self._model_users > 0:
                return
            embedder, self._embedder = self._embedder, None
            if self._asr_load_lock.acquire(blocking=False):
                try:
                    # держим models_lock: новый пользователь не появится, пока движок не выгружен
                    if self._asr.is_loaded:
                        self._asr.unload()
                finally:
                    self._asr_load_lock.release()
        del embedder
        gc.collect()

    def _start_preload(self) -> None:
        if self._asr.is_loaded:
            return
        try:
            threading.Thread(target=self._preload_asr, name="asr-preload", daemon=True).start()
        except Exception as exc:
            log.exception("не удалось запустить загрузку ASR")
            self._asr.set_error(str(exc))

    def _preload_asr(self) -> None:
        with self._asr_load_lock:
            with self._models_lock:
                if self._model_users == 0:
                    return
            if self._asr.is_loaded:
                return
            problem = load_engine(self._asr, self._create_asr_engine)
            if problem is not None:
                with self._models_lock:
                    active = self._model_users > 0
                if active:
                    self._tray.notify(self._tr.notify_asr_down_title,
                                      self._tr.notify_asr_down_body_fmt.format(problem=problem))
                return
            with self._models_lock:
                if self._model_users == 0:
                    self._asr.unload()

    def _load_and_recover(self) -> None:
        if self._cfg.keep_recordings_days > 0:
            prune_old_sessions(self._cfg.recordings_dir, self._cfg.keep_recordings_days)
        if not self._unfinished:
            return
        self._acquire_models()
        try:
            with self._asr_load_lock:
                problem = None if self._asr.is_loaded else load_engine(self._asr, self._create_asr_engine)
            if problem is not None:
                self._tray.notify(self._tr.notify_asr_down_title,
                                  self._tr.notify_asr_down_body_fmt.format(problem=problem))
                return
            self._tray.notify(self._tr.notify_recovering_title,
                              self._tr.notify_recovering_body_fmt.format(n=len(self._unfinished)))
            rms_map: dict[Track, float] = {"mic": self._cfg.effective_rms("mic"),
                                           "sys": self._cfg.effective_rms("sys")}
            ready = recover_sessions(self._unfinished, self._cfg.output_dir, self._asr, self._get_embedder(),
                                     self._models / "silero_vad.onnx", self._cfg.echo_similarity, min_rms=rms_map,
                                     ui_lang=self._cfg.ui_language, output_format=self._cfg.output_format)
            for path in ready:
                self._done(path)
            if len(ready) < len(self._unfinished):
                failed_n = len(self._unfinished) - len(ready)
                self._tray.notify(self._tr.notify_recover_partial_title,
                                  self._tr.notify_recover_partial_body_fmt.format(n=failed_n,
                                                                                  folder=self._cfg.recordings_dir))
        finally:
            self._release_models()

    def _start_call(self) -> CallSession:
        self._acquire_models()
        try:
            embedder = self._get_embedder()
            guard = AudioGuard(
                self._cfg.loopback_device_hint,
                on_switch=self._route_switched,
                on_silent=self._route_silent,
                on_warning=self._route_warning,
            )
            guard.start()
            try:
                self._host.refresh()
            except Exception as exc:
                log.warning("PortAudio не обновлён перед записью: %s", exc)

            def source(track: Track) -> AudioSource:
                if track == "mic":
                    return PyAudioSource(self._host, "mic", self._cfg.mic_device_hint)
                hint = guard.current_hint() or self._cfg.loopback_device_hint
                return PyAudioSource(self._host, "loopback", hint)

            call = CallSession(self._cfg, source, self._asr, embedder, self._models / "silero_vad.onnx",
                               refresh_host=self._host.refresh, guard=guard)
            call.start()
        except Exception:
            self._release_models()
            raise
        self._start_preload()
        self._ensure_live().show(call.session.segments_path)
        self._idle.reset()
        self._tray.notify(self._tr.notify_rec_started_title,
                          self._tr.notify_rec_started_body_fmt.format(hotkey=self._cfg.hotkey))
        return call

    def _route_switched(self, device: RenderDevice) -> None:
        self._tray.notify(self._tr.notify_route_title,
                          self._tr.notify_route_body_fmt.format(device=device.name))

    def _route_silent(self, device: RenderDevice | None) -> None:
        self._tray.notify(self._tr.notify_missing_title,
                          self._tr.notify_missing_body_fmt.format(
                              device=device.name if device is not None else "—", file="—"))

    def _route_warning(self, active: bool) -> None:
        self._tray.set_warning(self._tr.tray_warning if active else None)

    def _ensure_live(self) -> LiveWindow:
        if self._live is None:
            self._live = LiveWindow(self._cfg.ui_language, self._ui, on_stop=self._toggle,
                                    on_pause=self._toggle_pause)
        return self._live

    def _start_failed(self, reason: str) -> None:
        self._tray.set_warning(None)
        if self._live is not None:
            self._live.hide()
        self._tray.notify(self._tr.notify_rec_failed_title, reason)

    def _park_call(self, call: CallSession) -> None:
        call.park()
        self._tray.set_warning(None)
        if self._live is not None:
            self._live.hide()
        self._tray.notify(self._tr.notify_rec_saved_title, self._tr.notify_rec_saved_body)

    def _stop_call(self, call: CallSession) -> None:
        try:
            call.stop()
            if self._live is not None:
                self._live.set_finalizing()
            if self._asr.error is not None:
                self._park_call(call)
                return
            speakers = self._dialog.ask(self._cfg.speakers_dialog_timeout_s)
            if not self._asr.wait_ready(120.0):
                log.warning("ASR не готов за 120 с после остановки записи")
            if self._asr.error is not None:
                self._park_call(call)
                return
            path = call.finish(speakers)
            self._tray.set_warning(None)
            self._done(path, missing=call.remote_missing)
        except Exception as exc:
            log.exception("созвон не собран")
            self._tray.set_warning(None)
            self._tray.notify(self._tr.notify_finalize_failed_title,
                              self._tr.notify_finalize_failed_body_fmt.format(exc=exc, folder=call.session.root))
        finally:
            if self._live is not None:
                self._live.hide()
            self._release_models()

    def _done(self, path: Path, missing: bool = False) -> None:
        self._last = path
        self._tray.set_has_last(True)
        if not missing:
            self._tray.notify(self._tr.notify_done_title, path.name)
            return
        body = self._tr.notify_missing_body_fmt.format(device="—", file=path.name)
        self._tray.notify(self._tr.notify_missing_title, body)
        threading.Thread(target=show_message, args=(body, self._tr.notify_missing_title),
                         name="missing-audio-dialog", daemon=True).start()

    def _open_last(self) -> None:
        if self._last is not None and self._last.is_file():
            open_path(self._last)

    def _open_folder(self) -> None:
        self._cfg.recordings_dir.mkdir(parents=True, exist_ok=True)
        open_path(self._cfg.recordings_dir)

    def _open_config(self) -> None:
        cfg_path = app_data_dir() / "config.toml"
        if not cfg_path.is_file():
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text("# Call Recorder settings\n", encoding="utf-8")
        open_path(cfg_path)

    def _open_logs(self) -> None:
        log_dir = app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        open_path(log_dir)

    def _quit(self) -> None:
        self._stop_watch.set()
        call = self._controller.current()
        started = True
        if call is None:
            started = self._controller.wait_started(10.0)
            if started:
                call = self._controller.current()
        if call is not None:
            try:
                call.stop()
                call.park()
            except Exception:
                log.exception("ошибка остановки записи при выходе")
        self._hotkey.stop()
        self._dialog.stop()
        if self._live is not None:
            self._live.stop()
        if call is None and started:
            self._controller.wait_idle(10.0)
        self._asr.unload()
        with self._models_lock:
            embedder, self._embedder = self._embedder, None
        del embedder
        self._ui.stop()
        self._host.close()
