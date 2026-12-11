"""Тесты CLI: --version, --doctor и --recover."""
from __future__ import annotations

from pathlib import Path

import pytest

from call_recorder import cli
from call_recorder.config import default_config


def test_cli_version_prints_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--version"])
    assert code == 0
    assert "intel-arc-call-recorder" in capsys.readouterr().out


def test_cli_doctor_reports_missing_models_with_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cli, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(cli, "_probe_openvino", lambda: (["CPU"], None))
    monkeypatch.setattr(cli, "_probe_audio", lambda cfg: ("Mic OK", "Loopback OK", None))
    monkeypatch.setattr(cli, "routing_report", lambda: ("[OK] selected loopback: Mock",))
    code = cli.main(["--doctor"])
    out = capsys.readouterr().out
    assert code == 1
    assert "MISSING" in out
    assert "CPU" in out
    assert "Mic OK" in out


def test_cli_doctor_returns_zero_when_all_ready(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    models = tmp_path / "models"
    (models / "whisper-large-v3-turbo-int8-ov").mkdir(parents=True)
    (models / "whisper-large-v3-turbo-int8-ov" / "openvino_encoder_model.xml").write_text("<x/>", encoding="utf-8")
    (models / "silero_vad.onnx").write_bytes(b"1234")
    (models / "wespeaker_resnet34.onnx").write_bytes(b"1234")
    monkeypatch.setattr(cli, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cli, "models_dir", lambda: models)
    monkeypatch.setattr(cli, "_probe_openvino", lambda: (["CPU", "GPU"], None))
    monkeypatch.setattr(cli, "_probe_audio", lambda cfg: ("Mic OK", "Loopback OK", None))
    monkeypatch.setattr(cli, "routing_report", lambda: ("[OK] selected loopback: Mock",))
    code = cli.main(["--doctor"])
    out = capsys.readouterr().out
    assert code == 0
    assert "OK" in out
    assert "GPU" in out


def test_cli_recover_no_unfinished(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = default_config()
    cfg = cfg.__class__(**{**cfg.__dict__, "recordings_dir": tmp_path / "recs", "output_dir": tmp_path / "out"})
    monkeypatch.setattr(cli, "acquire_single_instance", lambda: True)
    monkeypatch.setattr(cli, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda _: cfg)
    code = cli.main(["--recover"])
    assert code == 0
    assert "0" in capsys.readouterr().out or "No unfinished" in capsys.readouterr().out


def test_cli_recover_refuses_while_tray_is_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    """--recover не должен трогать сессию, которую прямо сейчас пишет запущенный трей."""
    monkeypatch.setattr(cli, "acquire_single_instance", lambda: False)
    monkeypatch.setattr(cli, "load_config", lambda _: pytest.fail("config не должен читаться"))
    code = cli.main(["--recover"])
    assert code == 1
    assert "already running" in capsys.readouterr().out.lower()


def test_cli_recover_reports_bad_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "acquire_single_instance", lambda: True)
    monkeypatch.setattr(cli, "app_data_dir", lambda: tmp_path)
    monkeypatch.setattr(cli, "load_config", lambda _: (_ for _ in ()).throw(cli.ConfigError("битый config")))
    code = cli.main(["--recover"])
    assert code == 1
    assert "битый config" in capsys.readouterr().out
