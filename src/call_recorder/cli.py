"""Точка входа и CLI: запуск трея, диагностика (--doctor), дособирание (--recover), версия."""
from __future__ import annotations

import argparse
import importlib.metadata
import logging
import platform
import shutil
import sys
from collections.abc import Sequence

from call_recorder.app import ASR_MODEL, App
from call_recorder.asr_openvino import OpenVinoWhisper
from call_recorder.config import Config, ConfigError, default_config, load_config
from call_recorder.cpu_budget import apply_process_limits
from call_recorder.doctor_audio import routing_report
from call_recorder.i18n import strings
from call_recorder.models import Track
from call_recorder.paths import app_data_dir, models_dir
from call_recorder.pyaudio_source import PortAudioHost, PyAudioSource
from call_recorder.recovery import recover_sessions
from call_recorder.runtime import acquire_single_instance, setup_logging, show_message
from call_recorder.session import find_unfinished
from call_recorder.speakers import SpeakerEmbedder
from call_recorder.transcriber import SharedTranscriber, load_engine

log = logging.getLogger("cli")


def _version() -> str:
    try:
        return importlib.metadata.version("intel-arc-call-recorder")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


def _probe_openvino() -> tuple[list[str], str | None]:
    try:
        import openvino

        return list(openvino.Core().available_devices), None
    except Exception as exc:
        return [], str(exc)


def _probe_audio(cfg: Config) -> tuple[str | None, str | None, str | None]:
    host: PortAudioHost | None = None
    try:
        host = PortAudioHost()
        mic = PyAudioSource(host, "mic", cfg.mic_device_hint)
        lb = PyAudioSource(host, "loopback", cfg.loopback_device_hint)
        mic_desc = f"{mic.format.rate} Hz, {mic.format.channels} ch"
        lb_desc = f"{lb.format.rate} Hz, {lb.format.channels} ch"
        return mic_desc, lb_desc, None
    except Exception as exc:
        return None, None, str(exc)
    finally:
        if host is not None:
            host.close()


def _run_doctor() -> int:
    ok = True
    print(f"intel-arc-call-recorder {_version()} | Python {platform.python_version()} | {platform.platform()}")
    cfg_path = app_data_dir() / "config.toml"
    try:
        cfg = load_config(cfg_path)
        print(f"[OK] config: {cfg_path} (device={cfg.asr_device}, lang={cfg.language}, ui={cfg.ui_language}, "
              f"fmt={cfg.output_format}, hotkey={cfg.hotkey})")
    except ConfigError as exc:
        ok = False
        cfg = default_config()
        print(f"[ERR] config: {exc}")

    devices, ov_err = _probe_openvino()
    if ov_err:
        ok = False
        print(f"[ERR] OpenVINO: {ov_err}")
    else:
        status = "OK" if cfg.asr_device in devices or "CPU" in devices else "ERR"
        if status == "ERR":
            ok = False
        print(f"[{status}] OpenVINO devices: {devices} (configured: {cfg.asr_device})")

    mdir = models_dir()
    checks = [
        ("whisper", mdir / ASR_MODEL / "openvino_encoder_model.xml"),
        ("vad", mdir / "silero_vad.onnx"),
        ("speaker", mdir / "wespeaker_resnet34.onnx"),
    ]
    for name, path in checks:
        if path.is_file():
            size_mb = path.stat().st_size / (1024 * 1024)
            print(f"[OK] model {name}: {path} ({size_mb:.1f} MB)")
        else:
            ok = False
            print(f"[MISSING] model {name}: {path}")

    mic_desc, lb_desc, audio_err = _probe_audio(cfg)
    if audio_err:
        ok = False
        print(f"[ERR] audio WASAPI: {audio_err}")
    else:
        print(f"[OK] mic: {mic_desc} | loopback: {lb_desc}")
    for line in routing_report():
        print(line)

    rec_dir = cfg.recordings_dir
    probe_dir = rec_dir if rec_dir.exists() else rec_dir.parent
    if probe_dir.exists():
        free_gb = shutil.disk_usage(probe_dir).free / (1024 ** 3)
        print(f"[OK] recordings_dir: {rec_dir} ({free_gb:.1f} GB free)")
    unfinished = find_unfinished(rec_dir)
    print(f"[INFO] unfinished sessions: {len(unfinished)}")
    return 0 if ok else 1


def _run_recover() -> int:
    try:
        if not acquire_single_instance():
            print("Call Recorder is already running in the tray; stop it before --recover.")
            return 1
    except OSError as exc:
        print(f"ERROR: {exc}")
        return 1
    try:
        cfg = load_config(app_data_dir() / "config.toml")
    except ConfigError as exc:
        print(f"ERROR: config: {exc}")
        return 1
    unfinished = find_unfinished(cfg.recordings_dir)
    if not unfinished:
        print("No unfinished sessions (0).")
        return 0
    mdir = models_dir()
    shared = SharedTranscriber()
    err = load_engine(shared, lambda: OpenVinoWhisper(mdir / ASR_MODEL, cfg.asr_device, cfg.language))
    if err and cfg.asr_device == "GPU":
        err = load_engine(shared, lambda: OpenVinoWhisper(mdir / ASR_MODEL, "CPU", cfg.language))
    if err:
        print(f"ERROR: ASR unavailable: {err}")
        return 1
    embedder = SpeakerEmbedder(mdir / "wespeaker_resnet34.onnx")
    rms_map: dict[Track, float] = {"mic": cfg.effective_rms("mic"), "sys": cfg.effective_rms("sys")}
    ready = recover_sessions(
        unfinished, cfg.output_dir, shared, embedder, mdir / "silero_vad.onnx", cfg.echo_similarity,
        min_rms=rms_map, ui_lang=cfg.ui_language, output_format=cfg.output_format,
    )
    for path in ready:
        print(f"Recovered: {path}")
    return 0 if len(ready) == len(unfinished) else 1


def _run_tray() -> int:
    setup_logging(app_data_dir() / "logs")
    problem: str | None = None
    try:
        cfg = load_config(app_data_dir() / "config.toml")
    except ConfigError as exc:
        log.error("config.toml: %s", exc)
        cfg, problem = default_config(), str(exc)
    if not acquire_single_instance():
        show_message(strings(cfg.ui_language).notify_already_running)
        return 0
    apply_process_limits()
    try:
        App(cfg, problem).run()
    except Exception as exc:
        log.exception("критическая ошибка запуска")
        log_path = app_data_dir() / "logs" / "app.log"
        show_message(f"Call Recorder failed to start:\n{exc}\n\nLogs: {log_path}")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="call-recorder", description="Local Windows call recorder for Intel Arc")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--doctor", action="store_true", help="Check OpenVINO, models, config, and audio devices")
    parser.add_argument("--recover", action="store_true", help="Recover unfinished call recordings and exit")
    args = parser.parse_args(argv)
    if args.version:
        print(f"intel-arc-call-recorder {_version()}")
        return 0
    if args.doctor:
        return _run_doctor()
    if args.recover:
        return _run_recover()
    return _run_tray()


if __name__ == "__main__":
    sys.exit(main())
