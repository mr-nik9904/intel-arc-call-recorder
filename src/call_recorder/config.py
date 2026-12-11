"""Настройки программы из config.toml (все ключи необязательны)."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Literal

from call_recorder.errors import ConfigError
from call_recorder.hotkey import parse_hotkey
from call_recorder.models import Track
from call_recorder.paths import downloads_dir, recordings_dir

__all__ = ["Config", "ConfigError", "OutputFormat", "default_config", "load_config"]
OutputFormat = Literal["txt", "md", "json", "srt"]
_VALID_UI_LANGS = ("ru", "en")
_VALID_FORMATS = ("txt", "md", "json", "srt")
_LANG_CODE = re.compile(r"^[a-z]{2}$")
DEFAULT_SYS_RMS = 0.002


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
    loopback_device_hint: str = ""
    min_speech_rms_mic: float | None = None
    min_speech_rms_sys: float | None = None
    language: str = "ru"
    ui_language: str = "ru"
    output_format: OutputFormat = "txt"
    pause_reminder_min: int = 15
    idle_silence_min: int = 20
    keep_recordings_days: int = 0
    check_updates: bool = True

    def effective_rms(self, track: Track) -> float:
        """Раздельный порог речи: для sys по умолчанию ниже, чтобы не резать тихих собеседников."""
        if track == "mic":
            return self.min_speech_rms if self.min_speech_rms_mic is None else self.min_speech_rms_mic
        if self.min_speech_rms_sys is not None:
            return self.min_speech_rms_sys
        return min(self.min_speech_rms, DEFAULT_SYS_RMS)


def default_config(ui_language: str = "ru") -> Config:
    return Config(hotkey="ctrl+alt+r", recordings_dir=recordings_dir(ui_language), output_dir=downloads_dir(),
                  speakers_dialog_timeout_s=60, asr_device="GPU", mic_device_hint="", echo_similarity=0.6,
                  min_speech_rms=0.005, ui_language=ui_language)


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


def _bool(raw: Raw, key: str, default: bool) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"{key}: нужно true или false")
    return value


def _float(raw: Raw, key: str, default: float) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"{key}: нужно число, а не {type(value).__name__}")
    return float(value)


def _opt_float(raw: Raw, key: str) -> float | None:
    if key not in raw:
        return None
    return _float(raw, key, 0.0)


def _validate(cfg: Config) -> None:
    if not 0.0 < cfg.echo_similarity <= 1.0:
        raise ConfigError("echo_similarity: нужно число от 0 до 1")
    for key, val in (("min_speech_rms", cfg.min_speech_rms), ("min_speech_rms_mic", cfg.min_speech_rms_mic),
                     ("min_speech_rms_sys", cfg.min_speech_rms_sys)):
        if val is not None and not 0.0 <= val < 1.0:
            raise ConfigError(f"{key}: нужно число от 0 до 1 (тише — не распознаётся)")
    parse_hotkey(cfg.hotkey)
    if cfg.speakers_dialog_timeout_s < 1:
        raise ConfigError("speakers_dialog_timeout_s: нужно не меньше 1 секунды")
    if cfg.ui_language not in _VALID_UI_LANGS:
        raise ConfigError(f"ui_language: допустимо {', '.join(_VALID_UI_LANGS)}")
    if cfg.language != "auto" and not _LANG_CODE.match(cfg.language):
        raise ConfigError("language: нужно 'auto' или ISO-код языка (например 'ru', 'en')")
    if cfg.output_format not in _VALID_FORMATS:
        raise ConfigError(f"output_format: допустимо {', '.join(_VALID_FORMATS)}")
    for key, val in (("pause_reminder_min", cfg.pause_reminder_min),
                     ("idle_silence_min", cfg.idle_silence_min),
                     ("keep_recordings_days", cfg.keep_recordings_days)):
        if val < 0:
            raise ConfigError(f"{key}: должно быть >= 0")


def load_config(path: Path) -> Config:
    if not path.is_file():
        return default_config()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name}: ошибка разбора: {exc}") from exc
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ConfigError(f"{path.name}: неизвестные ключи: {', '.join(unknown)}")
    ui_lang = _str(raw, "ui_language", "ru").strip().lower()
    d = default_config(ui_lang if ui_lang in _VALID_UI_LANGS else "ru")
    fmt_raw = _str(raw, "output_format", d.output_format).strip().lower()
    if fmt_raw not in _VALID_FORMATS:
        raise ConfigError(f"output_format: допустимо {', '.join(_VALID_FORMATS)}")
    fmt: OutputFormat = fmt_raw  # type: ignore[assignment]
    cfg = Config(
        hotkey=_str(raw, "hotkey", d.hotkey),
        recordings_dir=_path(raw, "recordings_dir", d.recordings_dir),
        output_dir=_path(raw, "output_dir", d.output_dir),
        speakers_dialog_timeout_s=_int(raw, "speakers_dialog_timeout_s", d.speakers_dialog_timeout_s),
        asr_device=_str(raw, "asr_device", d.asr_device),
        mic_device_hint=_str(raw, "mic_device_hint", d.mic_device_hint),
        loopback_device_hint=_str(raw, "loopback_device_hint", d.loopback_device_hint),
        echo_similarity=_float(raw, "echo_similarity", d.echo_similarity),
        min_speech_rms=_float(raw, "min_speech_rms", d.min_speech_rms),
        min_speech_rms_mic=_opt_float(raw, "min_speech_rms_mic"),
        min_speech_rms_sys=_opt_float(raw, "min_speech_rms_sys"),
        language=_str(raw, "language", d.language).strip().lower(),
        ui_language=ui_lang,
        output_format=fmt,
        pause_reminder_min=_int(raw, "pause_reminder_min", d.pause_reminder_min),
        idle_silence_min=_int(raw, "idle_silence_min", d.idle_silence_min),
        keep_recordings_days=_int(raw, "keep_recordings_days", d.keep_recordings_days),
        check_updates=_bool(raw, "check_updates", d.check_updates),
    )
    _validate(cfg)
    return cfg
