"""Настройки программы из config.toml (все ключи необязательны)."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

from call_recorder.errors import ConfigError
from call_recorder.hotkey import parse_hotkey
from call_recorder.paths import downloads_dir, recordings_dir

__all__ = ["Config", "ConfigError", "default_config", "load_config"]


@dataclass(frozen=True)
class Config:
    hotkey: str
    recordings_dir: Path
    output_dir: Path
    speakers_dialog_timeout_s: int
    asr_device: str
    mic_device_hint: str
    echo_similarity: float
    min_speech_rms: float


def default_config() -> Config:
    return Config(hotkey="ctrl+alt+r", recordings_dir=recordings_dir(), output_dir=downloads_dir(),
                  speakers_dialog_timeout_s=60, asr_device="GPU", mic_device_hint="", echo_similarity=0.6,
                  min_speech_rms=0.005)


Raw = dict[str, object]


def _str(raw: Raw, key: str, default: str) -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise ConfigError(f"{key}: нужна строка, а не {type(value).__name__}")
    return value


def _path(raw: Raw, key: str, default: Path) -> Path:
    value = raw.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{key}: нужен путь строкой")
    return Path(value)


def _int(raw: Raw, key: str, default: int) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key}: нужно целое число, а не {type(value).__name__}")
    return value


def _float(raw: Raw, key: str, default: float) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"{key}: нужно число, а не {type(value).__name__}")
    return float(value)


def load_config(path: Path) -> Config:
    defaults = default_config()
    if not path.is_file():
        return defaults
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name}: ошибка разбора: {exc}") from exc
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ConfigError(f"{path.name}: неизвестные ключи: {', '.join(unknown)}")
    d = defaults
    cfg = Config(
        hotkey=_str(raw, "hotkey", d.hotkey),
        recordings_dir=_path(raw, "recordings_dir", d.recordings_dir),
        output_dir=_path(raw, "output_dir", d.output_dir),
        speakers_dialog_timeout_s=_int(raw, "speakers_dialog_timeout_s", d.speakers_dialog_timeout_s),
        asr_device=_str(raw, "asr_device", d.asr_device),
        mic_device_hint=_str(raw, "mic_device_hint", d.mic_device_hint),
        echo_similarity=_float(raw, "echo_similarity", d.echo_similarity),
        min_speech_rms=_float(raw, "min_speech_rms", d.min_speech_rms),
    )
    if not 0.0 < cfg.echo_similarity <= 1.0:
        raise ConfigError("echo_similarity: нужно число от 0 до 1")
    if not 0.0 <= cfg.min_speech_rms < 1.0:
        raise ConfigError("min_speech_rms: нужно число от 0 до 1 (тише — не распознаётся)")
    parse_hotkey(cfg.hotkey)  # опечатка в клавише — та же ошибка настроек с откатом на умолчания
    if cfg.speakers_dialog_timeout_s < 1:
        raise ConfigError("speakers_dialog_timeout_s: нужно не меньше 1 секунды")
    return cfg
