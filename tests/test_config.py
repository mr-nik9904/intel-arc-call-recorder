"""Настройки из config.toml: всё необязательно, ошибки называют ключ."""
from pathlib import Path

import pytest

from call_recorder.config import ConfigError, load_config
from call_recorder.paths import downloads_dir


def test_missing_config_gives_defaults(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "config.toml")
    assert cfg.hotkey == "ctrl+alt+r"
    # Не системные «Документы»: они в OneDrive, а записи звонков не должны уходить в облако
    assert cfg.recordings_dir == Path.home() / "Documents" / "Созвоны"
    assert cfg.output_dir == downloads_dir()
    assert (cfg.speakers_dialog_timeout_s, cfg.asr_device, cfg.mic_device_hint, cfg.echo_similarity) == (
        60, "GPU", "", 0.6)
    assert cfg.min_speech_rms == 0.005


def test_custom_values_from_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('hotkey = "ctrl+shift+f9"\noutput_dir = \'D:\\Расшифровки\'\necho_similarity = 0.7\n',
                    encoding="utf-8")
    cfg = load_config(path)
    assert cfg.hotkey == "ctrl+shift+f9"
    assert cfg.output_dir == Path("D:/Расшифровки")
    assert cfg.echo_similarity == 0.7


def test_unknown_key_reports_its_name(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('hotkeyy = "ctrl+alt+r"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="hotkeyy"):
        load_config(path)


def test_wrong_type_reports_key(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('speakers_dialog_timeout_s = "долго"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="speakers_dialog_timeout_s"):
        load_config(path)


def test_broken_toml_is_config_error(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("hotkey = \n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"config\.toml"):
        load_config(path)


def test_similarity_out_of_range_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("echo_similarity = 1.5\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="echo_similarity"):
        load_config(path)


def test_unknown_hotkey_key_is_config_error(tmp_path: Path) -> None:
    """Опечатка в горячей клавише → откат на умолчания с уведомлением, а не молчаливый незапуск."""
    path = tmp_path / "config.toml"
    path.write_text('hotkey = "ctrl+alt+unknownkey"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="hotkey"):
        load_config(path)


def test_speech_gate_is_configurable_and_checked(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("min_speech_rms = 0.002\n", encoding="utf-8")
    assert load_config(path).min_speech_rms == 0.002
    path.write_text("min_speech_rms = 2\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="min_speech_rms"):
        load_config(path)


def test_i18n_formats_and_split_rms_options(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        'language = "auto"\n'
        'ui_language = "en"\n'
        'loopback_device_hint = "Headphones"\n'
        'min_speech_rms_mic = 0.006\n'
        'min_speech_rms_sys = 0.0015\n'
        'output_format = "md"\n'
        'pause_reminder_min = 10\n'
        'idle_silence_min = 25\n'
        'keep_recordings_days = 30\n',
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.language == "auto"
    assert cfg.ui_language == "en"
    assert cfg.loopback_device_hint == "Headphones"
    assert cfg.effective_rms("mic") == 0.006
    assert cfg.effective_rms("sys") == 0.0015
    assert cfg.output_format == "md"
    assert (cfg.pause_reminder_min, cfg.idle_silence_min, cfg.keep_recordings_days) == (10, 25, 30)
    assert cfg.recordings_dir == Path.home() / "Documents" / "Calls"


def test_default_sys_rms_is_lower_than_mic(tmp_path: Path) -> None:
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.effective_rms("mic") == 0.005
    assert cfg.effective_rms("sys") == 0.002


def test_check_updates_can_be_disabled(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("check_updates = false\n", encoding="utf-8")
    assert load_config(path).check_updates is False
    path.write_text("check_updates = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="check_updates"):
        load_config(path)


@pytest.mark.parametrize("line", [
    'ui_language = "de"\n',
    'output_format = "docx"\n',
    'language = "123"\n',
    'language = "eng"\n',
    'pause_reminder_min = -1\n',
    'idle_silence_min = -5\n',
    'keep_recordings_days = -1\n',
])
def test_invalid_new_config_values_rejected(tmp_path: Path, line: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(line, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
