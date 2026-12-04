"""Стандартные папки берутся у Windows, а не собираются из строки."""
from pathlib import Path

from call_recorder.paths import app_data_dir, downloads_dir, models_dir


def test_known_folders_exist() -> None:
    assert downloads_dir().is_dir()


def test_runtime_folder_is_outside_appdata() -> None:
    assert app_data_dir() == Path.home() / ".call-recorder"
    assert models_dir() == app_data_dir() / "models"
